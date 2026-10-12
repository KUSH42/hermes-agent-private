---
name: project-tdb-audit-2026-05-17
description: Deep TUI audit 2026-05-17 — 273 issues found (67 HIGH / 105 MED / 101 LOW) across 7 domains; 10 specs drafted
metadata:
  type: project
---

Deep audit of all 199 Python files under hermes_cli/tui/, conducted 2026-05-17 using 7 parallel Opus subagents.

**Results:** 67 HIGH / 105 MED / 101 LOW = 273 total issues.

**Artifacts:**
- Report: `/home/xush/.hermes/tui_audit_report.md`
- Specs: `/home/xush/.hermes/spec_tdb_a.md` through `spec_tdb_j.md`

**Top issues by domain:**
- Core App: H-CA-1 (pane_manager.on_resize doesn't exist — v2 layout broken), H-CA-2 (app._queue_probe dead), H-CA-7 (session switch loses active_session_id before execvp), H-CA-9 (compact threshold reads wrong attr)
- Streaming: H-ST-1..7 (ring/ratchet ordering I-2 violation, flush missing resets, TGP wrong stdout)
- Tool Blocks: H-TB-2 (PlanSyncBroker runtime AssertionError), H-TB-3 (REMOVED state arms timer without is_mounted)
- Input: H-IN-1/2 (draft stash/restore silent data loss), H-IN-5 (history load silent empty)
- Widgets: H-WO-7 (nameplate hook leak on unregister failure), H-WO-10 (ThinkingWidget on_unmount nulls before super)
- Skin: H-SK-5 (double refresh_skin_consumers on hot-reload), H-SK-3 (apply swallows refresh_css failure)
- Animation: H-AN-1 (TTEWidget no on_unmount), H-AN-2 (SDF global canvas race)

**Spec priority order:** TDB-A (crashes) → TDB-B (thread safety) → TDB-C (session) → TDB-D (streaming) → TDB-E (lifecycle) → TDB-F (tool block phase) → TDB-G (skin) → TDB-H (input) → TDB-I (widgets) → TDB-J (MED sweep)

**Why:** Routine convergence audit post-main-merge. No concept.md version bump needed (these are all implementation issues against existing contracts).
