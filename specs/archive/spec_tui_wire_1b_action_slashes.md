# TUI-WIRE-1B — Action / Operational Slash Commands

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration` (verified against HEAD `9883fc2c9`; worktree review base `worktree-sync-main-and-wiring-specs` is a snapshot of the same branch)
**Addresses:** WIRE-1B-SNAPSHOT, WIRE-1B-REDRAW, WIRE-1B-RELOAD, WIRE-1B-RELOAD-SKILLS, WIRE-1B-COMPRESS, WIRE-1B-IMAGE, WIRE-1B-COPY, ~~WIRE-1B-PASTE~~ (superseded by WIRE-11 — see "Rule-7 conflict resolution" below), WIRE-1B-DEBUG, WIRE-1B-FAST
**Test file:** `tests/tui/test_wire_1b_action_slashes.py`
**Estimated tests:** 34 (was 37; -3 for WIRE-1B-PASTE deferral)

---

## Rule-7 conflict resolution (2026-05-20 amendment)

**WIRE-1B-PASTE is superseded by WIRE-11 (`spec_tui_wire_paste_preview_and_error_detail.md`).** WIRE-11 landed `/paste` ownership at `hermes_cli/tui/overlays/paste_preview.py::PastePreviewModal` between WIRE-1B's authoring and merge. The two semantics are incompatible:

- **WIRE-1B-PASTE intent:** clipboard-image attach via `app.cli._handle_paste_command()` (same pipeline as `/image`).
- **WIRE-11 actual:** text paste preview modal with normalize/replace controls.

Resolution: WIRE-1B's `/paste` branch was not implemented. A `WIRE-1B-PASTE: SKIPPED` block-comment lives in `hermes_cli/tui/services/commands.py` at the insertion site documenting the conflict. Image-paste remains reachable via `/image`. The 3 paste tests below (`test_paste_calls_handler_no_args`, `test_paste_empty_clipboard_still_consumes_slash`, `test_paste_exception_flashes_warning`) are **withdrawn from this spec** — re-asserting them would require deleting WIRE-11's modal. Acceptance criterion count for this spec is therefore 34 (37 − 3).

If clipboard-image-attach-via-slash is wanted in the TUI later, file a new spec that either (a) renames the binding (e.g. `/paste-image`), or (b) extends WIRE-11's PastePreviewModal with an image-attach branch when clipboard contents are binary.

---

## Summary

Second of three splits of TUI-WIRE-1 (action/operational slashes). Each command is registered in `hermes_cli/commands.py` and dispatched in the classic CLI (`cli.py`), but `hermes_cli/tui/services/commands.py::CommandsService.handle_tui_command` has no branch for any of them, so under the TUI they fall through to the unknown-command flash (`hermes_cli/tui/services/commands.py:249-250`, post-WIRE-16) instead of executing.

All ten candidates have an existing handler reachable via `app.cli._handle_*` (or `self.cli.<method>`) on the `HermesCLI` instance attached to the app. This spec wires a dispatch branch for each into `handle_tui_command` ahead of the unknown-command fallback (currently the `if re.match(r"^/[\w-]+", stripped):` block at `hermes_cli/tui/services/commands.py:242` — anchor by the marker, not the line number, because WIRE-1A/1C land in the same zone and will shift this number).

### Coordination with other WIRE specs

- **WIRE-1A (status/info slashes — APPROVED, not yet implemented)** and **WIRE-1C (agentic slashes — APPROVED, not yet implemented)** insert branches into the same `handle_tui_command` zone, all literal-string `==`/`startswith` matches against `stripped`. No slash name from WIRE-1B (`/snapshot`, `/snap`, `/redraw`, `/reload`, `/reload-skills`, `/compress`, `/image`, `/copy`, `/paste`, `/debug`, `/fast`) overlaps with WIRE-1A or WIRE-1C — verified by reading their spec headers; if landed out of order, branch order within the zone is irrelevant (no fall-through coupling between literal-string matches).
- **WIRE-2 (MCP picker — merged)** owns `/reload-mcp`; this spec deliberately excludes it. Confirmed `/reload-mcp` still routes through the classic-CLI path (`cli.py:9332-9337`).
- **WIRE-3 (/skills — merged)**, **WIRE-9/10 (help — merged)**, **WIRE-13b (gquota — merged)**, **WIRE-16 (unknown-slash UX — merged)** all sit above the unknown-cmd fallback marker. WIRE-1B branches insert into the same zone but in front of WIRE-16's registry-lookup block (verified at `hermes_cli/tui/services/commands.py:242-250`) so the unknown-command flash never fires for the ten wired names.

### Waiver assumption

The backlog notes a "WIRE-1B waiver" relaxing the usual rule that TUI slashes must not mutate global agent state without an undo path (`/compress` mutates conversation history; `/snapshot restore` mutates on-disk state; `/reload`/`/reload-skills` mutate runtime env/skill registry). The waiver is honoured here because each handler already exists on `HermesCLI`, is the documented entry point under the classic CLI, and has shipped behaviour the user opted into — wiring under the TUI is parity, not new policy. The waiver does **not** authorise:
- New irreversible side effects beyond what the existing CLI handler performs.
- Bypassing approval flows (none of the ten commands trigger the approval-overlay path).
- Skipping the unknown-command fallback (the unknown-cmd flash is still the safety net for typos).

**Out of scope (dropped):**
- `/clear` — already handled at `hermes_cli/tui/services/commands.py:205`.
- `/reload-mcp` — interactive confirmation flow; deferred to WIRE-2 (needs modal). Plain `/reload` and `/reload-skills` are in scope (both fire-and-forget against the CLI handler).

**Subsystems touched (2 max):**
1. `hermes_cli/tui/services/commands.py` — dispatcher (single insertion zone).
2. `app.cli` (root `cli.py`) `_handle_*` methods — called as-is, no signature changes.

The image attach path additionally touches `hermes_cli/tui/widgets/inline_media.py::AttachmentBar.add_image` indirectly through `_handle_image_command`, but the spec never reaches into the widget directly — the CLI handler owns that path today.

---

## Dispatcher contract

All branches go into `CommandsService.handle_tui_command` immediately before the registry-lookup block at `hermes_cli/tui/services/commands.py:242` (anchor by the `if re.match(r"^/[\w-]+", stripped):` marker, not the exact line — concurrent WIRE-1A/1C inserts will shift it). Pattern for each:

```python
if stripped == "/<name>" or stripped.startswith("/<name> "):
    try:
        app.cli._handle_<name>_command(stripped)
    except Exception:
        _log.exception("handle_tui_command: /<name> raised")
        app._flash_hint("/<name> failed — see log for details", 2.5, level=_WARN)
    return True
```

- `_log` is the module-level logger already declared at line 21 — no new import.
- `app._flash_hint` already imported via `_WARN` and used throughout this file.
- The classic CLI dispatcher passes `cmd_original` **with the leading `/` intact** (verified at `cli.py:9109`: `cmd_original = command.strip()`); handlers parse `parts = cmd_original.strip().split(None, 1)` and discard `parts[0]` (the `/word`) when extracting args (e.g. `_manual_compress` at `cli.py:10547`; `_handle_snapshot_command` at `cli.py:6833`). The spec therefore passes `stripped` (with the leading `/`) directly to each handler — matching the classic-CLI convention — and normalises only the `/snap` alias to `/snapshot` (see SNAPSHOT below).
- Returns `True` so the slash is consumed (will not be sent to the agent).

The `except Exception` block is mandatory and satisfies the exception-discipline rule (logs with `exc_info` via `_log.exception`, surfaces to the user). Per CLAUDE.md "See log for details" contract.

---

## WIRE-1B-SNAPSHOT — `/snapshot`, `/snap`

### Problem

Registered at `hermes_cli/commands.py:113-114`:
```python
CommandDef("snapshot", "Create or restore state snapshots of Hermes config/state", "Session",
           cli_only=True, aliases=("snap",), args_hint="[create|restore <id>|prune]"),
```
Backend at `cli.py:9367-9368` (`elif canonical == "snapshot": self._handle_snapshot_command(cmd_original)`). The TUI dispatcher has no `/snapshot` or `/snap` branch (grep against `hermes_cli/tui/services/commands.py` returns 0 hits for any of the candidate names).

`_handle_snapshot_command` (cli.py:6818) is the canonical dispatcher and already parses `create|restore|prune|list` sub-args via `parts = command.split()` / `subcmd = parts[1].lower() if len(parts) > 1 else "list"` (verified at cli.py:6833-6834).

### Fix

```python
if stripped == "/snapshot" or stripped == "/snap" or stripped.startswith("/snapshot ") or stripped.startswith("/snap "):
    try:
        # Preserve the leading slash to match the classic-CLI cmd_original convention
        # (cli.py:9109). Normalise the /snap alias → /snapshot so the handler's
        # canonical-word parser sees a uniform input.
        cmd_original = stripped.replace("/snap", "/snapshot", 1) if (
            stripped == "/snap" or stripped.startswith("/snap ")
        ) else stripped
        app.cli._handle_snapshot_command(cmd_original)
    except Exception:
        _log.exception("handle_tui_command: /snapshot raised")
        app._flash_hint("/snapshot failed — see log for details", 2.5, level=_WARN)
    return True
```

### Tests (5)

- `test_snapshot_dispatches_to_cli_handler` — `_handle_snapshot_command` is called with `"/snapshot create"` (leading slash preserved) when stripped is `/snapshot create`; returns True.
- `test_snap_alias_normalised_to_snapshot` — `_handle_snapshot_command` is called with `"/snapshot"` (not `"/snap"`) when stripped is `/snap`.
- `test_snap_alias_with_subcommand_normalises` — `/snap restore abc123` → handler called with `"/snapshot restore abc123"`.
- `test_snapshot_no_arg_consumed_and_dispatched` — `/snapshot` (bare) → handler called once with `"/snapshot"`; returns True; no WARN flash (usage text is handler's responsibility).
- `test_snapshot_handler_exception_flashes_warning` — handler raises; `_flash_hint` invoked with WARN level + `_log.exception` called; returns True (consumed).

---

## WIRE-1B-REDRAW — `/redraw`

### Problem

Registered at `hermes_cli/commands.py:95-96` (cli_only). Classic-CLI dispatch at `cli.py:9130-9134` calls `self._force_full_redraw()` (defined at `cli.py:2792`). No TUI branch.

Under Textual, classic-CLI buffer-recovery is irrelevant — the TUI needs `app.refresh(repaint=True, layout=True)` to force a screen repaint. Calling `_force_full_redraw` from inside the TUI would push raw escapes through prompt_toolkit's stdout proxy, which Textual screen-management swallows or repaints over (parallel comment under `/clear` at `cli.py:9141-9143` documents the same hazard for screen-clear escapes).

### Fix

TUI-native repaint, do **not** call `app.cli._force_full_redraw()`:

```python
if stripped == "/redraw":
    try:
        app.refresh(repaint=True, layout=True)
    except Exception:
        _log.exception("handle_tui_command: /redraw raised")
        app._flash_hint("/redraw failed — see log for details", 2.5, level=_WARN)
    else:
        app._flash_hint("✓ UI redrawn", 1.5)  # il-glyph-exempt: pre-DSR literal
    return True
```

### Tests (3)

- `test_redraw_calls_app_refresh_with_repaint_and_layout` — `app.refresh` called once with `repaint=True, layout=True`.
- `test_redraw_does_not_call_force_full_redraw` — `app.cli._force_full_redraw` is NOT invoked (assert MagicMock not called).
- `test_redraw_flashes_confirmation_on_success` — `_flash_hint` called with the redrawn message + 1.5s duration.

---

## WIRE-1B-RELOAD — `/reload`

### Problem

Registered at `hermes_cli/commands.py:294-295`. Classic-CLI dispatch at `cli.py:9329-9332`:
```python
elif canonical == "reload":
    from hermes_cli.config import reload_env
    count = reload_env()
    print(f"  Reloaded .env ({count} var(s) updated)")
```
`reload_env` defined at `hermes_cli/config.py:4984`. No TUI branch — falls through to unknown-command flash.

### Fix

```python
if stripped == "/reload":
    try:
        from hermes_cli.config import reload_env
        count = reload_env()
    except Exception:
        _log.exception("handle_tui_command: /reload raised")
        app._flash_hint("/reload failed — see log for details", 2.5, level=_WARN)
    else:
        app._flash_hint(f"✓ Reloaded .env ({count} var(s))", 2.0)  # il-glyph-exempt: pre-DSR literal
    return True
```

### Tests (3)

- `test_reload_calls_reload_env` — `reload_env` called once; `_flash_hint` shows the count.
- `test_reload_zero_vars_still_flashes` — `reload_env` returns 0; flash text contains `"0 var(s)"`.
- `test_reload_exception_flashes_warning` — `reload_env` raises; WARN flash + `_log.exception`.

---

## WIRE-1B-RELOAD-SKILLS — `/reload-skills`

### Problem

Registered at `hermes_cli/commands.py:298-299`. Classic-CLI dispatch at `cli.py:9338-9340`:
```python
elif canonical == "reload-skills":
    with self._busy_command(self._slow_command_status(cmd_original)):
        self._reload_skills()
```
No TUI branch. `_reload_skills` is on `HermesCLI` (cli.py:10982); long-running (full skill rescan) — must be off the UI thread.

### Fix

Run in a Textual worker thread (`thread=True`) so the UI doesn't block.

**Note on `_busy_command` safety from a worker** (defined at `cli.py:4146-4167`): the context manager does two things — (a) `_cprint(f"⏳ {status}")` which writes through prompt_toolkit's `StdoutProxy` (thread-safe by design), and (b) `_hermes_app.call_from_thread(setattr, _hermes_app, "command_running", True)` which is the official Textual cross-thread bridge. Both are safe from a worker. However, the classic-CLI dispatcher at `cli.py:9338-9340` is the site that wraps `_reload_skills()` in `_busy_command`; calling `app.cli._reload_skills()` directly from the TUI worker does **not** invoke `_busy_command`, so the ⏳ banner never prints under the TUI. That is the intended behaviour here — the TUI surfaces progress via its own outer `_flash_hint("Reloading skills…", 1.5)` and the closing success flash, not via stdout-proxy spinner frames which would compete with Textual's screen state. No output redirection needed.

Surface completion via a flash on the main thread using `app.call_from_thread`.

```python
if stripped == "/reload-skills":
    def _do_reload() -> None:
        from textual.worker import get_current_worker
        worker = get_current_worker()
        try:
            app.cli._reload_skills()
        except Exception as exc:
            _log.exception("handle_tui_command: /reload-skills worker raised")
            if not worker.is_cancelled:
                app.call_from_thread(
                    app._flash_hint,
                    "/reload-skills failed — see log for details",
                    2.5,
                    level=_WARN,
                )
        else:
            if not worker.is_cancelled:
                app.call_from_thread(app._flash_hint, "✓ Skills reloaded", 2.0)  # il-glyph-exempt: pre-DSR literal
    app.run_worker(_do_reload, thread=True, group="reload-skills", exclusive=True)
    app._flash_hint("Reloading skills…", 1.5)
    return True
```

Note: `exclusive=True` collapses concurrent invocations into one (a user mashing the command shouldn't fork N rescans). Outer `_flash_hint` runs synchronously to give immediate feedback.

### Tests (4)

- `test_reload_skills_schedules_worker_thread` — `app.run_worker` called with `thread=True, group="reload-skills", exclusive=True`.
- `test_reload_skills_flashes_pending_message` — outer `_flash_hint("Reloading skills…", 1.5)` called before returning.
- `test_reload_skills_worker_success_calls_from_thread` — direct unit test of the closure: stub worker, assert `call_from_thread` invoked with the success message.
- `test_reload_skills_worker_exception_flashes_warning` — closure with `_reload_skills` raising; `call_from_thread` invoked with WARN-level flash.

---

## WIRE-1B-COMPRESS — `/compress`

### Problem

Registered at `hermes_cli/commands.py:109-110` (`args_hint="[focus topic]"`). Classic-CLI dispatch at `cli.py:9306-9307`:
```python
elif canonical == "compress":
    self._manual_compress(cmd_original)
```
No TUI branch. Compression is long-running and mutates conversation history.

### Fix

Verified by reading `_manual_compress` (`cli.py:10524-`): it is a plain **synchronous** method. It wraps its own work in `with self._busy_command("Compressing context..."):` at `cli.py:10552`, then performs the synchronous LLM round-trip (seconds-to-tens-of-seconds) plus history mutation. Blocking the TUI event loop on it is unacceptable. Wrap the call in a worker thread, identical pattern to WIRE-1B-RELOAD-SKILLS. The inner `_busy_command` self-wrap is safe from a worker (same rationale as RELOAD-SKILLS — `_cprint` is thread-safe via `StdoutProxy`; the `command_running` reactive is set via `call_from_thread`).

```python
if stripped == "/compress" or stripped.startswith("/compress "):
    cmd_for_handler = stripped  # preserve leading slash; cli.py:10547 splits on ws
    def _do_compress() -> None:
        from textual.worker import get_current_worker
        worker = get_current_worker()
        try:
            app.cli._manual_compress(cmd_for_handler)
        except Exception:
            _log.exception("handle_tui_command: /compress worker raised")
            if not worker.is_cancelled:
                app.call_from_thread(
                    app._flash_hint,
                    "/compress failed — see log for details",
                    2.5,
                    level=_WARN,
                )
        else:
            if not worker.is_cancelled:
                app.call_from_thread(app._flash_hint, "✓ Context compressed", 2.0)  # il-glyph-exempt: pre-DSR literal
    app.run_worker(_do_compress, thread=True, group="compress", exclusive=True)
    app._flash_hint("Compressing context…", 1.5)
    return True
```

`exclusive=True` collapses double-presses. The CLI handler prints status through `StdoutProxy` (via the internal `_busy_command` self-wrap at cli.py:10552 + downstream `_cprint` calls in `_manual_compress`) — safe from a worker, same rationale as RELOAD-SKILLS.

### Tests (5)

- `test_compress_schedules_worker_thread` — `app.run_worker` called with `thread=True, group="compress", exclusive=True`.
- `test_compress_flashes_pending_message` — outer `_flash_hint("Compressing context…", 1.5)` invoked synchronously before return.
- `test_compress_worker_success_passes_full_args` — closure extracted from captured `run_worker` first-positional; invoke for `/compress fix bug`; assert `app.cli._manual_compress` called with `"/compress fix bug"` (leading slash preserved); `call_from_thread` invoked with success flash.
- `test_compress_worker_exception_flashes_warning` — closure with `_manual_compress` raising; `call_from_thread` invoked with WARN-level flash; `_log.exception` called.
- `test_compress_mid_stream_still_consumes_slash` — dispatcher invoked while `app.cli.agent` is mid-stream (stub state); slash returns `True` (consumed) and `app.run_worker` is still scheduled — gating against double-compress is the CLI handler's responsibility, not the wiring layer.

---

## WIRE-1B-IMAGE — `/image <path>`

### Problem

Registered at `hermes_cli/commands.py:325-326` (`cli_only=True, args_hint="<path>"`). Classic-CLI dispatch at `cli.py:9327-9328`:
```python
elif canonical == "image":
    self._handle_image_command(cmd_original)
```
No TUI branch. `_handle_image_command` (cli.py:7055) validates the path and attaches via the AttachmentBar pipeline (`hermes_cli/tui/widgets/inline_media.py:590` `add_image`).

### Fix

```python
if stripped == "/image" or stripped.startswith("/image "):
    try:
        app.cli._handle_image_command(stripped)
    except Exception:
        _log.exception("handle_tui_command: /image raised")
        app._flash_hint("/image failed — see log for details", 2.5, level=_WARN)
    else:
        app._flash_hint("✓ Image attached", 1.5)  # il-glyph-exempt: pre-DSR literal
    return True
```

Bare `/image` (no path) is forwarded to the CLI handler, which is responsible for printing usage / flashing — do not pre-validate here. Keeps the spec a pure wiring layer.

### Tests (4)

- `test_image_with_path_calls_handler` — `/image /tmp/foo.png` → `_handle_image_command("/image /tmp/foo.png")` (leading slash preserved); success flash `"✓ Image attached"` invoked.
- `test_image_bare_no_clipboard_image_still_consumes_slash` — `/image` (no path; handler is responsible for printing usage and may return normally without raising) → `_handle_image_command("/image")`; return value is `True` (slash consumed, not forwarded to agent); even if the handler internally rejects the empty path, no WARN flash fires unless it raises.
- `test_image_exception_flashes_warning` — handler raises; WARN flash; no success flash.
- `test_image_success_flashes_confirmation` — handler returns normally for `/image /tmp/foo.png`; `_flash_hint` called with `("✓ Image attached", 1.5)`.

---

## WIRE-1B-COPY — `/copy`

### Problem

Registered at `hermes_cli/commands.py:321-322` (`cli_only=True, args_hint="[number]"`). Classic-CLI dispatch at `cli.py:9321-9322`:
```python
elif canonical == "copy":
    self._handle_copy_command(cmd_original)
```
No TUI branch. `_handle_copy_command` (cli.py:7017) reads from session history and writes to the system clipboard; the `[number]` arg picks which assistant turn to copy.

### Fix

```python
if stripped == "/copy" or stripped.startswith("/copy "):
    try:
        app.cli._handle_copy_command(stripped)
    except Exception:
        _log.exception("handle_tui_command: /copy raised")
        app._flash_hint("/copy failed — see log for details", 2.5, level=_WARN)
    else:
        app._flash_hint("✓ Copied to clipboard", 1.5)  # il-glyph-exempt: pre-DSR literal
    return True
```

The classic CLI also prints "Copied" / error inline through `StdoutProxy`. Add a TUI flash on the no-exception path so the user gets immediate confirmation without watching the stdout-proxy area. If the handler internally short-circuits (no prior response to copy), it returns normally (no raise) — the flash will be a false positive in that one case; acceptable since the handler's own printed message remains visible. Symmetric with `/image` and `/paste`.

### Tests (3)

- `test_copy_calls_handler_with_args` — `/copy 2` → `_handle_copy_command("/copy 2")` (leading slash preserved); success flash invoked.
- `test_copy_no_prior_response_still_consumes_slash` — `/copy` (no number; handler may internally short-circuit when no assistant turn exists) → `_handle_copy_command("/copy")`; return value `True`; no WARN flash unless handler raises.
- `test_copy_exception_flashes_warning` — handler raises; WARN flash; no success flash.

---

## ~~WIRE-1B-PASTE — `/paste`~~ (WITHDRAWN — see Rule-7 conflict resolution at spec head)

Superseded by WIRE-11 (PastePreviewModal). Original problem/fix/tests retained below for historical reference only; they are NOT part of this spec's acceptance criteria.

### Problem (historical)

Registered at `hermes_cli/commands.py:323-324` (`cli_only=True`). Classic-CLI dispatch at `cli.py:9325-9326`:
```python
elif canonical == "paste":
    self._handle_paste_command()
```
No TUI branch. `_handle_paste_command` (cli.py:6944) extracts a clipboard image to a temp file and attaches it through the same AttachmentBar pipeline as `/image`. Takes no arg.

### Fix (historical — NOT implemented)

```python
if stripped == "/paste":
    try:
        app.cli._handle_paste_command()
    except Exception:
        _log.exception("handle_tui_command: /paste raised")
        app._flash_hint("/paste failed — see log for details", 2.5, level=_WARN)
    else:
        app._flash_hint("✓ Pasted from clipboard", 1.5)  # il-glyph-exempt: pre-DSR literal
    return True
```

### Tests (historical — withdrawn)

- ~~`test_paste_calls_handler_no_args`~~
- ~~`test_paste_empty_clipboard_still_consumes_slash`~~
- ~~`test_paste_exception_flashes_warning`~~

---

## WIRE-1B-DEBUG — `/debug`

### Problem

Registered at `hermes_cli/commands.py:329`. Classic-CLI dispatch at `cli.py:9323-9324`:
```python
elif canonical == "debug":
    self._handle_debug_command()
```
No TUI branch. `_handle_debug_command` (cli.py:10619) builds a support bundle (system info + log tail) and uploads it; long-running and network-bound.

There is **no** `debug_mode` reactive on `HermesApp` (grep returns 0 hits). `/debug` is NOT a mode toggle — the registry text says "Upload debug report (system info + logs) and get shareable links". The "toggle debug mode" framing in the task brief is wrong; treat it as the upload action.

### Fix

Long-running + network → worker thread:

```python
if stripped == "/debug":
    def _do_debug() -> None:
        from textual.worker import get_current_worker
        worker = get_current_worker()
        try:
            app.cli._handle_debug_command()
        except Exception:
            _log.exception("handle_tui_command: /debug worker raised")
            if not worker.is_cancelled:
                app.call_from_thread(
                    app._flash_hint,
                    "/debug failed — see log for details",
                    2.5,
                    level=_WARN,
                )
    app.run_worker(_do_debug, thread=True, group="debug", exclusive=True)
    app._flash_hint("Uploading debug bundle…", 2.0)
    return True
```

**Asymmetry note:** unlike RELOAD-SKILLS and COMPRESS, the success branch deliberately does **not** schedule a `call_from_thread(_flash_hint, "✓ …")`. `_handle_debug_command` prints the shareable upload URL via `StdoutProxy`; flashing a generic "done" message would draw the user's attention away from the just-printed link. The pending flash + classic-CLI stdout output is the intended UX.

### Tests (3)

- `test_debug_schedules_worker_thread` — `app.run_worker(_, thread=True, group="debug", exclusive=True)`.
- `test_debug_flashes_pending_message` — outer flash `"Uploading debug bundle…"` invoked synchronously.
- `test_debug_worker_exception_flashes_warning` — closure with `_handle_debug_command` raising; `call_from_thread` invoked with WARN flash.

---

## WIRE-1B-FAST — `/fast`

### Problem

Registered at `hermes_cli/commands.py:166-168` (subcommands: `normal`, `fast`, `status`, `on`, `off`). Classic-CLI dispatch at `cli.py:9304-9305`:
```python
elif canonical == "fast":
    self._handle_fast_command(cmd_original)
```
No TUI branch. The "toggle Fast mode (Opus only)" framing in the task brief is wrong — registry says `OpenAI Priority Processing / Anthropic Fast Mode`; eligibility is determined by `hermes_cli/models.py:1989 model_supports_fast_mode`. No `fast_mode` reactive on `HermesApp` (grep: 0 hits). The TUI surface is just dispatch — `_handle_fast_command` (cli.py:10467) owns the toggle/status/eligibility logic.

### Fix

```python
if stripped == "/fast" or stripped.startswith("/fast "):
    try:
        app.cli._handle_fast_command(stripped)
    except Exception:
        _log.exception("handle_tui_command: /fast raised")
        app._flash_hint("/fast failed — see log for details", 2.5, level=_WARN)
    return True
```

### Tests (4)

- `test_fast_bare_calls_handler_with_keyword_only` — `/fast` → `_handle_fast_command("/fast")` (leading slash preserved).
- `test_fast_status_passes_subcommand` — `/fast status` → `_handle_fast_command("/fast status")`.
- `test_fast_on_non_opus_model_still_consumes_slash` — handler returns normally (it owns eligibility check via `model_supports_fast_mode` at `models.py:1989`; an ineligible model prints its own decline message); return value `True`; no WARN flash unless handler raises.
- `test_fast_exception_flashes_warning` — handler raises; WARN flash.

---

## Implementation order

1. **WIRE-1B-REDRAW** first — TUI-native (no `app.cli` call), simplest, exercises the dispatch insertion pattern in isolation.
2. **WIRE-1B-RELOAD**, **WIRE-1B-COPY**, **WIRE-1B-PASTE**, **WIRE-1B-IMAGE**, **WIRE-1B-FAST**, **WIRE-1B-SNAPSHOT** — synchronous CLI handler calls, same template. Order within this group is free.
3. **WIRE-1B-RELOAD-SKILLS**, **WIRE-1B-COMPRESS**, and **WIRE-1B-DEBUG** last — worker-thread pattern, needs `app.run_worker` + `call_from_thread` plumbing. Implement after the synchronous template is settled so the worker variant can reuse the test scaffolding for stubbing `_flash_hint`.

All branches MUST be inserted ABOVE the unknown-command fallback `if re.match(r"^/[\w-]+", stripped):` block (currently at `hermes_cli/tui/services/commands.py:242`; anchor by the marker — concurrent WIRE-1A/1C work will shift the line number). Order among the new branches within that zone is irrelevant — each is a literal-string `==`/`startswith` match, no fall-through coupling.

---

## Test file layout

```python
# tests/tui/test_wire_1b_action_slashes.py

class TestWire1bSnapshot: ...        # 5 tests
class TestWire1bRedraw: ...          # 3 tests
class TestWire1bReload: ...          # 3 tests
class TestWire1bReloadSkills: ...    # 4 tests
class TestWire1bCompress: ...        # 5 tests
class TestWire1bImage: ...           # 4 tests
class TestWire1bCopy: ...            # 3 tests
class TestWire1bPaste: ...           # 3 tests
class TestWire1bDebug: ...           # 3 tests
class TestWire1bFast: ...            # 4 tests
# Total: 37 tests
```

All tests use a `types.SimpleNamespace` app with `MagicMock` for `cli`, `_flash_hint`, `run_worker`, `call_from_thread`, `refresh`. `CommandsService(app)` instantiated directly; no full app run. Each test calls `svc.handle_tui_command("/<cmd> ...")` and asserts:
1. The expected backend call (handler or `app.refresh`).
2. The `_flash_hint` invocations (count, args, WARN level).
3. The return value (`True` for all wired branches).

For worker tests (RELOAD-SKILLS, COMPRESS, DEBUG), the closure is extracted via the captured `run_worker` first-positional-arg and invoked directly with a stubbed `get_current_worker()` returning `is_cancelled=False`.

**Worker stub pattern (mandatory)**: stub via `monkeypatch.setattr("textual.worker.get_current_worker", lambda: SimpleNamespace(is_cancelled=False))` — **not** `unittest.mock.patch("textual.worker.get_current_worker")` and **not** patching a local rebinding. The closure imports `get_current_worker` from `textual.worker` inside the function body, so the target must be the canonical module attribute. `monkeypatch.setattr` resolves the dotted path at the source module, which the in-function `from textual.worker import get_current_worker` then picks up. This pattern is also required across the AUD7/AUD8/RND test suites; do not invent a new mock surface for this spec.

---

## Review responses (pass 1)

**HIGH-1 — `reload_env` line wrong.** Fixed. Verified `def reload_env() -> int:` at `hermes_cli/config.py:4984` (HEAD `9883fc2c9`). Spec body updated.

**MED-2 — `lstrip("/")` sloppy.** Fixed. Verified the classic-CLI dispatcher sets `cmd_original = command.strip()` at `cli.py:9109` — the leading `/` is **preserved** in the argument passed to every `_handle_*` method. Handlers split on whitespace and discard `parts[0]` (e.g. `_manual_compress` at `cli.py:10547`). The spec now passes `stripped` (with `/`) to every handler and normalises only the `/snap` alias via `stripped.replace("/snap", "/snapshot", 1)`. Dispatcher contract updated; SNAPSHOT, COMPRESS, IMAGE, COPY, FAST fix blocks all aligned. Test assertions updated to expect the leading slash.

**MED-3 — `_busy_command` safety from worker.** Verified by reading `cli.py:4146-4167`. `_busy_command` writes through prompt_toolkit's `StdoutProxy` via `_cprint` (thread-safe) and bridges reactive writes via `_hermes_app.call_from_thread(setattr, ...)` (canonical Textual cross-thread API). Both are safe from a worker. The TUI worker calls `app.cli._reload_skills()` directly, **bypassing** the dispatcher-level `_busy_command` wrapper at `cli.py:9338-9340`, so the ⏳ banner never prints under the TUI — intentional, because the TUI surfaces progress via its own `_flash_hint` outer call. No output redirection needed. Justification added to spec.

**MED-4 — `/compress` sync claim unverified.** Verified by reading `_manual_compress` at `cli.py:10524`. It is a plain synchronous method, and it self-wraps in `with self._busy_command("Compressing context..."):` at `cli.py:10552`, then performs a synchronous LLM round-trip (seconds-to-tens-of-seconds) plus history mutation. Blocking the event loop on it is unacceptable. Rewrote the COMPRESS fix block to use the worker-thread pattern identical to RELOAD-SKILLS (`exclusive=True`, outer pending flash, success/error `call_from_thread` flashes). Implementation order section updated to move COMPRESS into the worker group.

**MED-5 — Missing success flash on /image, /paste, /copy.** Fixed. Added `else: app._flash_hint("✓ <verb>", 1.5)` branches with `il-glyph-exempt: pre-DSR literal` markers to all three. The trade-off for `/paste` and `/copy` (handler may internally short-circuit on empty clipboard / no prior response without raising, producing a false-positive success flash) is documented inline — acceptable because the handler's own stdout-proxy message remains visible, and the alternative (introspecting handler return values) is a wider scope change than wiring.

**LOW-1 — Edge-case tests missing.** Added 7 tests:
- `test_snapshot_no_arg_consumed_and_dispatched`
- `test_image_bare_no_clipboard_image_still_consumes_slash`
- `test_image_success_flashes_confirmation`
- `test_paste_empty_clipboard_still_consumes_slash`
- `test_copy_no_prior_response_still_consumes_slash`
- `test_fast_on_non_opus_model_still_consumes_slash`
- `test_compress_mid_stream_still_consumes_slash`

Total tests went 30 → 37; estimated-tests header and `test_file_layout` block both updated.

**LOW-2 — Worker stub pattern callout.** Added a "Worker stub pattern (mandatory)" paragraph to the test scaffolding section. Specifies `monkeypatch.setattr("textual.worker.get_current_worker", ...)` and explains why `unittest.mock.patch` on a local rebinding fails (the closure resolves `get_current_worker` via `from textual.worker import get_current_worker` inside the function body, so patching must hit the module attribute, not the call site).

**LOW-3 — `/reload-mcp` + `/clear` dropped.** Confirmed; no action needed. Already noted in the Out-of-scope block (`/clear` handled at line 205, `/reload-mcp` deferred to WIRE-2 for the modal flow).
