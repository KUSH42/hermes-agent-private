# TUI Wiring — `/curator` Overlay + Slash Entries Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TUI-WIRE-6 (curator overlay)
**Test file:** `tests/tui/test_wire_6_curator_overlay.py`
**Estimated tests:** 15

Previously combined with TUI-WIRE-5 in `spec_tui_wire_kanban_curator_overlays.md`
(now deleted). Split per pass-1 review.

**Hard dep:** WIRE-K-MUTATIONS in `spec_tui_wire_5_kanban_overlay.md`
(introduces shared `_async_delegate` helper this spec consumes). Land that
spec first.

---

## Verified upstream facts

- `hermes_cli/curator.py` CLI shell — `register_cli` at line 480, subs at lines
  **489-565** (12 verified subs): `status` (489), `run` (492), `pause` (508),
  `resume` (511), `pin` (514), `unpin` (518), `restore` (522), `list-archived`
  (526), `archive` (529), `prune` (536), `backup` (554), `rollback` (565).
- `agent/curator.py` is the runtime/service (1781 lines). `load_state()`
  returns a strict whitelist (verified at `agent/curator.py:68-94`):
  `{last_run_at, last_run_duration_seconds, last_run_summary,
  last_run_summary_shown_at, last_report_path, paused, run_count}`. It has
  **no `skills` map and no `pinned` list** — pass-2 spec was wrong to read
  `load_state()["pinned"]`. (Pass-2 fix HIGH-1.)
- Real per-skill metadata lives in **`tools/skill_usage.py`**:
  `agent_created_report()` (line 592) returns rows
  `{name, state, pinned, last_used_at, last_viewed_at, last_patched_at,
  last_activity_at, activity_count, created_by, created_at, archived_at,
  use_count, view_count, patch_count}`. `set_pinned(name, bool)` (line 455)
  performs the atomic write under `_usage_file_lock()`. Used today by
  `hermes_cli/curator.py:41,87,242,255,274`.
- Skill filesystem root is **`get_hermes_home() / "skills"`** (i.e.
  `~/.hermes/skills/`), verified at `agent/curator.py:67,1206,1215,1251,1338`
  and `tools/skill_usage.py:58`. Archive lives at
  `~/.hermes/skills/.archive/`. `~/.claude/skills/` is Claude Code's tree
  and is NOT owned by curator. (Pass-2 fix HIGH-2.)
- Console script: `pyproject.toml:213` → `hermes`. All subprocess delegation
  uses `hermes curator <sub>`, NOT `python -m hermes_cli curator` (no
  `__main__.py` exists). (Pass-1 fix HIGH-1.)
- Overlay base: `ModalOverlayMixin` + `Widget` (`hermes_cli/tui/overlays/reference.py:6`).

---

## Read/write split rationale (pass-2 MED-1)

Reads go **in-process** by calling `tools.skill_usage.agent_created_report()`
directly, optionally augmented by a filesystem walk for orphan / non-agent
skills. No subprocess; no JSON parsing layer in the TUI. The overlay's hot
path is a single in-process function call returning a list of dicts already
shaped for display.

Writes (`pin`/`unpin`/`run`/`pause`/`resume`/`restore`) shell to
`hermes curator <sub>` even though `set_pinned()` is in-process-callable.
**Reason (explicit, MED-1):** the CLI is the single audit surface for
curator mutations — it emits log lines, invokes the same validation, and
keeps lockstep with non-TUI invocations (cron jobs, manual shell). In-process
pin would diverge from CLI pin under heavy churn (different code path,
different log lines, harder to debug). One write path = one set of bugs and
one audit trail. The cost is a ~50ms subprocess per pin/unpin, which is
acceptable for a manual action.

---

## WIRE-C-READ-API — In-process status via `skill_usage.agent_created_report()` (pass-2 HIGH-1)

### Problem

Pass-2 spec proposed adding `list_skills_status()` to `agent/curator.py`
that read `load_state()["pinned"]` / `load_state()["skills"]`. Neither key
exists — `_default_state()` whitelist (`agent/curator.py:68-94`) has only
scheduler bookkeeping. The real per-skill data already lives in
`tools/skill_usage.py:agent_created_report()` (and the underlying
`.usage.json` keyed by skill name with `pinned`, `last_used_at`,
`last_patched_at`, `state`, etc.).

### Fix

Add a thin adapter `list_skills_status()` in `agent/curator.py` that
**does not invent a new state schema**. It composes existing sources:

1. Call `tools.skill_usage.agent_created_report()` — returns
   agent-created skill rows with `name`, `pinned`, `state`,
   `last_used_at`, `last_viewed_at`, `last_patched_at`,
   `last_activity_at`, `activity_count`, `archived_at`, `created_by`.
2. Walk `_skills_root()` (= `get_hermes_home() / "skills"`) for orphans
   — directories with `SKILL.md` not present in the agent-created list
   (manually-installed / hub-installed skills). For each orphan, emit a
   row with `pinned=False`, `state=None`, `last_*=None`, `kind="external"`.
3. Walk `_archive_root()` (= `_skills_root() / ".archive"`) for archived
   skills. Tag `kind="archived"`. If the name appears in
   `agent_created_report()` with `state == STATE_ARCHIVED`, prefer the
   report row's fields; else emit minimal stub.
4. Sort: live agent-created (alphabetical), then external (alphabetical),
   then archived (alphabetical).

Return type:

```python
def list_skills_status() -> list[dict]:
    """Enumerate skills under ~/.hermes/skills/ with curator-relevant metadata.

    Pure read. Composes tools.skill_usage.agent_created_report() with a
    filesystem walk of _skills_root() and _archive_root() for orphans /
    archived entries.

    Row keys:
        name: str                       — skill directory name
        kind: str                       — "agent" | "external" | "archived"
        pinned: bool
        state: str | None               — STATE_ACTIVE | STATE_STALE | STATE_ARCHIVED | None
        last_activity_at: str | None    — ISO8601
        last_used_at: str | None
        last_patched_at: str | None
        path: str                       — absolute SKILL.md path
        size_bytes: int                 — SKILL.md size
    """
```

Implementation notes:

- `_skills_root()` returns `get_hermes_home() / "skills"` (NOT
  `~/.claude/skills/`). Mirrors existing private helpers at
  `agent/curator.py:67,1206`.
- `_archive_root()` returns `_skills_root() / ".archive"`. Mirrors
  `tools/skill_usage.py:99 _archive_dir()`.
- Lazy-import `tools.skill_usage` inside the function to keep
  `agent/curator.py` import-light for callers that only need
  `load_state` / `maybe_run_curator`.
- Empty dirs / missing roots return `[]`, never raise. Per-row IO
  errors degrade to `size_bytes=0`, never raise.
- No new `pinned`/`skills` keys are added to curator's state.json.

### Tests (4)

- `test_list_skills_status_returns_empty_when_no_skills_dir` — temp
  `HERMES_HOME` with no `skills/` dir; returns `[]`.
- `test_list_skills_status_reflects_agent_created_report_pinned` —
  monkeypatch `agent_created_report` to return `[{"name":"foo","pinned":True,...}]`;
  result row for `foo` has `pinned=True`, `kind="agent"`.
- `test_list_skills_status_marks_external_orphans` — filesystem has
  `~/.hermes/skills/bar/SKILL.md` but `agent_created_report()` returns
  `[]`; row for `bar` has `kind="external"`, `pinned=False`,
  `state is None`.
- `test_list_skills_status_marks_archived_kind` — skill at
  `~/.hermes/skills/.archive/baz/SKILL.md`; row has `kind="archived"`.

---

## WIRE-C-OVERLAY — `CuratorOverlay(ModalOverlayMixin, Widget)`

### Problem

No curator overlay. Skills × last-run × pinned × idle-days is the natural
read-only surface.

### Fix

New module `hermes_cli/tui/overlays/curator.py`. Compose: `Static#curator-title`,
`DataTable#curator-status` columns `[name, kind, last_run, pinned, idle_days,
size]`. Reactive `_skill_count: int`. Row key bindings: `p` pin, `u` unpin,
`r` restore — each enqueues worker delegate (WIRE-C-ACTIONS).

`_curator_bridge.fetch_status_sync()` calls `agent.curator.list_skills_status()`
(WIRE-C-READ-API) in-process; lazy import to avoid TUI cold-start cost.

### Tests (5)

- `test_curator_overlay_constructs`
- `test_status_populates_table`
- `test_p_key_on_row_invokes_pin_delegate`
- `test_u_key_invokes_unpin_delegate`
- `test_r_key_invokes_restore_delegate`

---

## WIRE-C-SLASH — Register `/curator` head + subs

### Problem

`commands.py` has no `/curator`. `_SUB_CATALOG` lacks curator entries.

### Fix

Add after `/kanban` branch:

```python
if cmd_parts and cmd_parts[0] == "/curator":
    return await _handle_curator(app, cmd_parts[1:], stripped)
```

```python
_CURATOR_SUBS = (
    "status", "run", "pause", "resume",
    "pin", "unpin", "restore",
    "archive", "prune", "backup", "rollback", "list-archived",
)  # 12 — verified hermes_cli/curator.py:489-565
```

`_handle_curator`:

- `/curator` or `/curator status` → open overlay (worker fetch via WIRE-C-READ-API).
- `/curator pin <name>` / `unpin` / `restore` → worker delegate via subprocess
  `hermes curator <sub> <name>` (HIGH-1).
- `/curator run [--budget N]` / `pause` / `resume` → delegate.
- `archive` / `prune` / `backup` / `rollback` / `list-archived` → flash
  "use CLI" (filesystem-heavy).

Edge case (pass-1 LOW-1): `/curator pin <name>` where `<name>` does not exist
in `list_skills_status()` → flash "curator pin: skill <name> not found";
do not invoke subprocess.

### Tests (5)

- `test_curator_head_opens_overlay`
- `test_curator_pin_delegates_via_hermes_console_script` — argv[0] == `"hermes"`,
  argv == `["hermes", "curator", "pin", "<name>"]`.
- `test_curator_pin_nonexistent_skill_flashes` (pass-1 LOW-1) — skill not in
  the cached `list_skills_status()` snapshot → flash, no subprocess.
- `test_curator_pause_resume_delegate`
- `test_curator_archive_flashes_cli_redirect`

---

## WIRE-C-FLASH — Result feedback + auto-refresh

### Problem

Curator delegates need same `flash + auto-refresh overlay if open` behavior
as kanban.

### Fix

Reuse `_async_delegate` helper from `spec_tui_wire_5_kanban_overlay.md`
WIRE-K-MUTATIONS; parameterize CLI head (`"curator"`). After mutation,
if `CuratorOverlay` is open, re-run `fetch_status_sync` and `populate`.

### Tests (1)

- `test_pin_refreshes_overlay_when_open` — covers happy path; failure /
  timeout flash paths are covered by WIRE-K-MUTATIONS tests in the kanban
  spec (same helper).

---

## Implementation order

1. WIRE-C-READ-API — adds `list_skills_status()` to `agent/curator.py`.
   Must land first; WIRE-C-OVERLAY's fetch path imports it.
2. WIRE-C-OVERLAY — base widget.
3. WIRE-C-SLASH — depends on overlay + `_async_delegate` from kanban spec.
4. WIRE-C-FLASH — final glue.

---

## Out of scope (explicit)

- `curator archive/prune/backup/rollback/list-archived`: filesystem-heavy;
  CLI-only.
- Reimplementing curator's atomic state.json write contract in-process.
- Concept-doc updates.

---

## Test file layout

```python
# tests/tui/test_wire_6_curator_overlay.py

class TestCuratorReadAPI: ...     # 4   (agent.curator.list_skills_status)
class TestCuratorOverlay: ...     # 5
class TestCuratorSlash: ...       # 5
class TestCuratorFlash: ...       # 1
# Total: 15
```

All tests headless. Subprocess paths mock `subprocess.run`. Worker decorator
paths assert `safe_call_from_thread` use (IL-CFT-1).
`TestCuratorReadAPI` uses `tmp_path` + monkeypatched `HOME`.

---

## Review responses (pass 1)

| ID | Issue | Resolution |
|----|-------|------------|
| HIGH-1 | `python -m hermes_cli curator` broken | All subprocess sites use `hermes curator <sub>`. Test `test_curator_pin_delegates_via_hermes_console_script` pins argv[0]. |
| HIGH-2 | `list_skills_status()` missing from `agent/curator.py` | New dedicated issue WIRE-C-READ-API defines exact return shape (name/kind/path/last_run_ts/idle_days/pinned/size_bytes), filesystem walk (`~/.claude/skills/` + `.archive/`), and the join with `load_state()["pinned"]`. 3 tests cover it. |
| MED-1 | Wrong line range (was 39-464) | Corrected to 489-565 (`register_cli` subparsers); `_cmd_*` definitions live at 39-464. |
| MED-3 | Board env-pin race | N/A for curator (no board concept); kanban spec handles it. |
| LOW-1 | Edge case: pin nonexistent skill | `test_curator_pin_nonexistent_skill_flashes` added to WIRE-C-SLASH. |
| LOW-2 | Read/write split rationale | Added rationale section (filesystem read vs atomic state.json write). |

---

## Review responses (pass 2)

| ID | Issue | Resolution |
|----|-------|------------|
| HIGH-1 | `load_state()["pinned"]` does not exist (verified `agent/curator.py:68-94` whitelist) | WIRE-C-READ-API rewritten. Status is composed from `tools.skill_usage.agent_created_report()` (already returns `pinned`/`name`/`last_*`) plus a filesystem walk for orphans/archived. No new key added to curator's state.json. The `_default_state()` whitelist is unchanged. |
| HIGH-2 | Wrong skills root (`~/.claude/skills/` is Claude Code's tree) | `_skills_root()` = `get_hermes_home() / "skills"` (`~/.hermes/skills/`). `_archive_root()` = `_skills_root() / ".archive"`. Spec text and test fixtures use `HERMES_HOME`, not `HOME`/`~/.claude/`. Verified-facts section now states the boundary explicitly. |
| MED-1 | Read/write split rationale undercut (`set_pinned` is in-process callable) | Rationale section rewritten. Writes stay on subprocess for explicit reasons: single audit surface, single log channel, lockstep with cron/manual CLI invocations. ~50ms cost acceptable for manual actions. Decision documented in spec, not implicit. |
| LOW-1 | Test count at ceiling after rewrite | Test count raised to 15 (was 14): `TestCuratorReadAPI` grows from 3 → 4 (added orphan/external case). Under the 35-test split criterion. Test layout block updated. |
