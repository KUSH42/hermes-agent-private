# TUI Wiring — `/kanban` Overlay + Slash Entries Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TUI-WIRE-5 (kanban overlay)
**Test file:** `tests/tui/test_wire_5_kanban_overlay.py`
**Estimated tests:** 29

Previously combined with TUI-WIRE-6 in `spec_tui_wire_kanban_curator_overlays.md`
(now deleted). Split per pass-1 review: combined count was 42, over the 35 ceiling
in `~/.claude/CLAUDE.md`.

---

## Premise correction (read before reviewing)

Verified against worktree `sync-main-and-wiring-specs` (HEAD `5aad12a30`):

- `spec_tui_wire_skills_slash_entry.md` is `APPROVED` but scoped to `/skills`
  (WIRE-SKL-1..4). It does not register `/kanban`.
- `grep -n "kanban" hermes_cli/tui/services/commands.py` → zero hits.
- `grep -rln "kanban" hermes_cli/tui/` → zero hits.

This spec must register the slash head itself.

---

## Verified upstream facts

- `hermes_cli/kanban.py` argparse `build_parser` lives at lines 191-803. Top-level
  `sub.add_parser` calls span the range **226-787**. Verified count:
  **36 top-level subs** (pass-2 brief said 33; that count truncated at `watch`
  on line 606 and missed 12 subs between 621 and 787). Verify with
  `grep -c "sub\.add_parser" hermes_cli/kanban.py` → 43 total, of which 36
  are top-level `sub.add_parser` and 7 are nested `boards_sub.add_parser`.
  Cite source lines on implement, do not assume the count from this spec.
- Catalogue (verified at `hermes_cli/kanban.py:226-787`): `init` (226), `boards`
  group (229, with nested actions list/create/rm/switch/show/rename/set-workdir
  at 242/250/269/278/284/289/296), `create` (305), `swarm` (353), `list`/`ls`
  alias (374), `show` (408), `assign` (425), `reclaim` (430), `reassign` (440),
  `diagnostics` (459, alias `diag`), `link` (481), `unlink` (484), `claim`
  (489), `comment` (498), `complete` (506), `edit` (517), `block` (538),
  `schedule` (544), `unblock` (550), `archive` (553), `tail` (565), `dispatch`
  (570), `daemon` (585), `watch` (606), `stats` (621), `notify-subscribe`
  (627), `notify-list` (642), `notify-unsubscribe` (649), `log` (659), `runs`
  (668), `heartbeat` (689), `assignees` (698), `context` (706), `specify`
  (714), `decompose` (750), `gc` (787).
  Note: `hb`, `asg`, `ctx` are Python variable names in `kanban.py`, not
  argparse aliases — the only top-level aliases are `ls` (for `list`) and
  `diag` (for `diagnostics`).
- Console script: `pyproject.toml:213` → `hermes = "hermes_cli.main:main"`.
  There is **no** `hermes_cli/__main__.py`; subprocess delegation MUST use
  the console script `hermes`, not `python -m hermes_cli`. (Pass-1 fix HIGH-1.)
- Board env-pin: `hermes_cli/main.py:1328-1346` (`_pin_kanban_board_env`)
  documents that overlay mutations and shelled `hermes kanban` calls can
  resolve to **different** boards unless `HERMES_KANBAN_BOARD` is pinned.
  Overlay must read it (or fall back to `kanban_db.get_current_board()`) and
  propagate it on every subprocess env. (Pass-1 fix MED-3.)
- Overlay base: `ModalOverlayMixin` + `Widget`; closest template is
  `hermes_cli/tui/overlays/reference.py:33` (`ReferenceModal`). Copy
  scroll/dismiss/focus pattern; do not subclass — kanban is dynamic data.

---

## Read/write split rationale (pass-1 LOW-2)

Reads use **in-process** `kanban_db` imports — fast, no sqlite write-lock
contention, and the overlay's data path is hot (every list refresh, every
show). Writes (mutations) go through `subprocess.run` of `hermes kanban
<sub>` — the CLI is the single source of truth for write semantics
(atomicity, run-state validation, event-stream emission). Reimplementing
the 13 mutating subs in-process would fork the schema-write surface
across two binaries; subprocess delegation keeps writes serial through one
code path and lets the CLI handle the sqlite write-lock retry already
encoded there.

---

## WIRE-K-CATALOG — Register `/kanban` head + first-token completion catalog

### Problem

`commands.py` has no `/kanban` branch. Tab completion via `_slash_parse.py`
will not suggest subs.

### Fix

In `hermes_cli/tui/services/commands.py` after the `/sessions` branch (~line 117):

```python
if cmd_parts and cmd_parts[0] == "/kanban":
    return await _handle_kanban(app, cmd_parts[1:], stripped)
```

Add module-level constant `_KANBAN_SUBS: tuple[str, ...]` mirroring the 36
verified subs. Include `"boards"` as a leaf completion token even though
its nested sub-actions delegate back out to the CLI (per LOW-2 — TUI
catalog surfaces the head; nested actions flash "use CLI"). Export via
`_slash_parse._SUB_CATALOG["/kanban"] = _KANBAN_SUBS`.
Out of scope: `boards` nested sub-actions — flash "use CLI" for `kanban boards *`.

### Tests (5)

- `test_kanban_head_dispatches` — `/kanban` (no sub) opens overlay default list.
- `test_kanban_unknown_sub_flashes` — `/kanban frob` → flash "unknown kanban sub"
  + first 3 valid subs.
- `test_slash_catalog_contains_kanban_subs` — `_SUB_CATALOG["/kanban"]` length
  == 36; spot-check `"list"`, `"show"`, `"comment"`, `"boards"`.
- `test_slash_catalog_contains_late_range_kanban_subs` — spot-check the
  621-787 range explicitly: `"specify"`, `"gc"`, `"stats"`, `"heartbeat"`
  all present in `_SUB_CATALOG["/kanban"]`.
- `test_kanban_alias_ls_routes_to_list` — `/kanban ls` reaches same handler.

---

## WIRE-K-OVERLAY — `KanbanOverlay(ModalOverlayMixin, Widget)` skeleton

### Problem

No overlay class exists. Need list view (default), show pane (replaces list
when row activated), and Esc/q dismiss parity with `ReferenceModal`.

### Fix

New module `hermes_cli/tui/overlays/kanban.py`:

- Class `KanbanOverlay(ModalOverlayMixin, Widget)` — mirrors `reference.py:33`.
- Compose: `Static#kanban-title`, `DataTable#kanban-list` (`cursor_type="row"`),
  `Vertical#kanban-show.hidden`.
- Reactive `_mode: Literal["list", "show"] = "list"`; watcher toggles `.hidden`.
- Reactive `_board_slug: str` — captured from `HERMES_KANBAN_BOARD` env at
  `on_mount`, else `kanban_db.get_current_board()`. Pinned for the overlay's
  lifetime; mutations propagate this slug as `--board <slug>` on every
  subprocess invocation (see WIRE-K-MUTATIONS).
- `populate_list(tasks: list[dict])` — pure; tasks already fetched.
- `populate_show(task_id: str, payload: dict)`.
- Keys: `escape`/`q` → dismiss; `enter` on list row → `_mode="show"`;
  `b`/`backspace` from show → `_mode="list"`.

CSS in `hermes_cli/tui/styles.css`: copy `ReferenceModal` block, retitle.

### Tests (7)

- `test_overlay_constructs_without_app`
- `test_default_mode_is_list`
- `test_populate_list_fills_data_table` — 3 fake rows; columns
  `id/title/state/assignee`.
- `test_enter_on_row_switches_to_show_mode`
- `test_b_key_returns_to_list_mode`
- `test_escape_dismisses_overlay`
- `test_overlay_board_slug_pinned_from_env` — set `HERMES_KANBAN_BOARD=foo`;
  mount overlay; `overlay._board_slug == "foo"` even if `kanban_db.current`
  flips during the overlay's lifetime.

---

## WIRE-K-LIST-LOAD — `/kanban list|ls` fetches via worker, populates overlay

### Problem

Fetch must not block UI; `kanban list` opens a sqlite connection.

### Fix

New helper `hermes_cli/tui/services/_kanban_bridge.py`:

```python
def fetch_list_sync(args: list[str], board: str | None) -> list[dict]:
    """Calls kanban_db in-process (no subprocess). Returns _task_to_dict rows
    (kanban.py:59)."""
```

In `commands.py::_handle_kanban`: `/kanban` / `/kanban list [...]` / `/kanban
ls [...]` → `@work(thread=True)` method using `safe_call_from_thread` (IL-CFT-1);
on success `app.call_from_thread(overlay.populate_list, rows)`; show overlay.

### Tests (5)

- `test_list_load_uses_worker_thread`
- `test_list_load_populates_overlay`
- `test_list_load_empty_renders_empty_state` (pass-1 LOW-1) — fetcher returns
  `[]`; overlay shows "no tasks on board <slug>"; no exception.
- `test_list_load_failure_flashes_error` — `_log.exception` called.
- `test_list_load_safe_call_from_thread` — IL-CFT-1 enforced.

---

## WIRE-K-SHOW — `/kanban show <id>` renders show pane

### Problem

Need detail view with comments + events.

### Fix

`_kanban_bridge.fetch_show_sync(task_id, board) -> dict | None`. Parse
`cmd_parts[1] == "show"`, require `cmd_parts[2]`. Missing task → flash
"kanban: task <id> not found on board <slug>"; do not open overlay.

### Tests (4)

- `test_show_with_id_populates_show_pane`
- `test_show_missing_id_flashes_usage` — `/kanban show` (no id).
- `test_show_unknown_id_flashes_not_found`
- `test_show_renders_comments_and_events`

---

## WIRE-K-COMMENT — `/kanban comment <id> <text>` small input

### Problem

Adding a comment is the one mutation worth doing in-TUI.

### Fix

If `cmd_parts[1] == "comment"`:
- Require id + text. If text missing, push a minimal `InputModal`
  (`hermes_cli/tui/overlays/_text_prompt.py`); on submit, route through
  worker delegate (WIRE-K-MUTATIONS).
- Inline text: bypass modal, delegate directly.
- Archived-task case (pass-1 LOW-1): delegate returns rc != 0 with stderr
  "task <id> is archived" → flash "kanban comment: task is archived"; do
  not refresh overlay.

### Tests (4)

- `test_comment_without_text_opens_input_modal`
- `test_comment_with_inline_text_delegates_directly`
- `test_comment_modal_submit_invokes_delegate`
- `test_comment_on_archived_task_flashes_archived` (pass-1 LOW-1).

---

## WIRE-K-MUTATIONS — Worker-delegated mutating subs

### Problem

Subs `assign`, `reclaim`, `reassign`, `claim`, `complete`, `edit`, `block`,
`schedule`, `unblock`, `archive`, `link`, `unlink`, `create` need writes.
Reimplementing in TUI is wasted scope.

### Fix

`_kanban_bridge.delegate_sync(args: list[str], board: str | None) -> tuple[int, str, str]`:

```python
def delegate_sync(args, board):
    env = os.environ.copy()
    if board:
        env["HERMES_KANBAN_BOARD"] = board   # MED-3: pin
    cp = subprocess.run(
        ["hermes", "kanban", *args],         # HIGH-1: console script
        env=env, capture_output=True, text=True, timeout=20,
    )
    return cp.returncode, cp.stdout, cp.stderr
```

Worker calls it; on completion flash `"kanban <sub>: ok"` (rc==0) else
`"kanban <sub> failed (rc={rc}): {stderr.splitlines()[0]}"`. Refresh
overlay list view if open.

Out of scope: `daemon`/`dispatch`/`watch`/`tail`/`swarm` → WIRE-K-ADVANCED.

### Tests (4)

- `test_mutation_delegates_via_hermes_console_script` — argv[0] == `"hermes"`,
  argv[1] == `"kanban"`. No `python -m hermes_cli`.
- `test_mutation_propagates_board_env` — `HERMES_KANBAN_BOARD` in subprocess
  env matches overlay `_board_slug`.
- `test_mutation_success_flashes_ok_and_refreshes_list`
- `test_mutation_timeout_flashes_timeout` — `subprocess.TimeoutExpired`.

---

## Implementation order

1. WIRE-K-OVERLAY — base widget so subsequent issues target a real DOM.
2. WIRE-K-CATALOG — slash head + sub catalogue.
3. WIRE-K-LIST-LOAD — establishes `_kanban_bridge` + worker pattern.
4. WIRE-K-SHOW — second read path; locks worker contract.
5. WIRE-K-MUTATIONS — introduces shared `_async_delegate` helper (also
   consumed by `spec_tui_wire_6_curator_overlay.md`).
6. WIRE-K-COMMENT — depends on WIRE-K-MUTATIONS.

---

## Test file layout

```python
# tests/tui/test_wire_5_kanban_overlay.py

class TestKanbanCatalog: ...     # 5
class TestKanbanOverlay: ...     # 7
class TestKanbanListLoad: ...    # 5
class TestKanbanShow: ...        # 4
class TestKanbanComment: ...     # 4
class TestKanbanMutations: ...   # 4
# Total: 29
```

All tests headless. Subprocess paths mock `subprocess.run`. Worker decorator
paths assert `safe_call_from_thread` use (IL-CFT-1).

---

## Review responses (pass 1)

| ID | Issue | Resolution |
|----|-------|------------|
| HIGH-1 | `python -m hermes_cli` is broken (no `__main__.py`) | All subprocess sites use `hermes` console script (`pyproject.toml:213`). Test `test_mutation_delegates_via_hermes_console_script` pins argv[0]. |
| MED-1 | Wrong line range (was 226-750) | Range corrected to 226-614 (top-level subs); `build_parser` itself spans 191-803. |
| MED-2 | Sub count off by 3 (was 36) | Recount: 33. `_KANBAN_SUBS` tuple length pinned in `test_slash_catalog_contains_kanban_subs`. |
| MED-3 | Board env-pin race (`main.py:1288-1302`) | `KanbanOverlay._board_slug` pinned at mount; `delegate_sync` sets `HERMES_KANBAN_BOARD` on subprocess env. Tests: `test_overlay_board_slug_pinned_from_env`, `test_mutation_propagates_board_env`. |
| LOW-1 | Edge cases | Added `test_list_load_empty_renders_empty_state`, `test_comment_on_archived_task_flashes_archived`. |
| LOW-2 | Read/write split rationale | Added rationale section. |

---

## Review responses (pass 2)

| ID | Issue | Resolution |
|----|-------|------------|
| HIGH-1 | Pass-2 brief mis-stated sub count as 33; actual top-level `sub.add_parser` count is **36**, spanning lines 226-787 (not 226-614). Pass-2 catalog truncated at `watch` (606), omitting `stats`, `notify-subscribe`, `notify-list`, `notify-unsubscribe`, `log`, `runs`, `heartbeat`, `assignees`, `context`, `specify`, `decompose`, `gc` (12 subs). | Catalogue extended to all 36 subs (lines 226-787). `test_slash_catalog_contains_kanban_subs` asserts `len == 36`. New test `test_slash_catalog_contains_late_range_kanban_subs` spot-checks `"specify"` and `"gc"` (and `"stats"`, `"heartbeat"`) from the 621-787 range. Test count 28 → 29. Verified by `grep -c "sub\.add_parser" hermes_cli/kanban.py` → 43 total = 36 top-level + 7 nested `boards_sub.add_parser`. |
| LOW-2 (refinement) | `boards` should appear in `_KANBAN_SUBS` even though its sub-actions delegate to CLI. | Catalog now explicitly lists `"boards"` as a leaf completion token; `test_slash_catalog_contains_kanban_subs` spot-checks it; nested `kanban boards *` invocations continue to flash "use CLI" per existing out-of-scope policy. |
| Narrative | Line range "226-614" was wrong (truncated at `watch`). | Corrected to "226-787" in upstream-facts section and catalogue heading. Pass-1 MED-1/MED-2 entries above retain their original (now-superseded) wording for review-history continuity; pass-2 row authoritative. |
