# Spec DA-A — Thread-safety convergence (worker → loop marshalling)

Status: **IMPLEMENTED**
Owner: TUI / services layer
Audit issues: C4, C5, H1, H2, H3, H4 (see `tui-deep-audit-2026-05-17.md`)

## Problem

Several worker-thread bodies write state read on the event loop without
`safe_call_from_thread`. The canonical helper exists in
`hermes_cli/tui/services/_thread_utils.py` but its application is inconsistent —
boolean flags are exempted "because GIL", which leaves real toggle races
unmarshalled. This is the largest hidden-race surface in the codebase.

## Concrete sites

| ID    | File:line                          | Issue                                                                                           |
|-------|------------------------------------|-------------------------------------------------------------------------------------------------|
| TSF-1 | `services/io.py:174-192`           | Reactive writes (`status_output_dropped`, `status_output_pressure`) + plain counter increment from worker thread |
| TSF-2 | `services/sessions.py:321, 349`    | `index.add_session`/`remove_session` called directly from `@work(thread=True)` bodies; `SessionIndex` has an internal `threading.RLock` but mutations still execute on the worker thread, bypassing reactive watcher dispatch on the event loop |
| TSF-4 | `services/bash_service.py:157`     | `self._running = False` set from worker finally; read by event-loop reentry guard — not marshalled through canonical helper |
| TSF-5 | `services/watchers.py:159`         | `_git_poll_in_flight = False` toggle from worker finally; races event-loop `_trigger_git_poll` at L116 |
| TSF-6 | `services/theme.py:40, 86`         | Module-level `_skin_consumers` list mutated without lock from any constructing thread           |

Note: `response_flow.py:_mount_emoji` (formerly TSF-3) is **exempt** — that call
site explicitly checks whether it is already on the event loop and branches
accordingly; it is not inside a `@work(thread=True)` body and is documented as
safe to call from either context.

## Acceptance criteria

1. All five TSF sites route mutations through `safe_call_from_thread(self.app, fn, …)`.
2. `_skin_consumers` is protected by a `threading.RLock` or migrated to a
   thread-confined data structure (event-loop-only access; constructor calls go
   through marshalling).
3. New invariant gate `test_invariants.py::test_worker_thread_marshalling`:
   AST sweep over `services/*.py` flags any `@work(thread=True)`-decorated
   function whose body contains:
   - `self.app.<reactive_name> =` (where reactive names are the set of class-level
     `reactive()`-assigned attributes on `HermesApp`)
   - bare `self.app.call_from_thread(...)` not wrapped by `safe_call_from_thread`
   - direct write to a known shared collection: `_skin_consumers` append/remove,
     or any `SessionIndex` method call without prior lock acquisition
   The sweep does **not** cover `response_flow.py` (see exempt note above).
4. The gate must allow explicit `# il-thread-1-exempt: <reason>` overrides
   following the IL-8 vocabulary discipline (valid keywords: "safe to skip",
   "event-loop only", "detached", "unavailable").

## Test plan

- `tests/tui/test_io_service_thread_safety.py` — stress test that pumps 1 000
  chunks from a worker thread; assert reactive watchers fire on the event loop
  only and the final counter matches expected.
- `tests/tui/test_sessions_index_concurrent.py` — kill + create racing; assert
  no duplicate session IDs and no `KeyError` in index.
- `tests/tui/test_watchers_git_poll_race.py` — schedule 100 polls with an
  artificial delay; assert no double-fire.
- Update `feedback_*` memory if the gate surfaces additional sites.

## Out of scope

Service-level redesign. This spec only marshals existing mutations; it does not
restructure ownership.
