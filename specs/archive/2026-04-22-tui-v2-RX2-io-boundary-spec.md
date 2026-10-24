# RX2 — I/O Boundary Enforcement (safe subprocess + lint)

**Status:** IMPLEMENTED

**Date:** 2026-04-22
**Scope:** Hermes TUI (`hermes_cli/tui/`) only. Not a rewrite of agent-runtime async subprocess.
**Parent proposal:** `/home/xush/.hermes/2026-04-22-tui-redesign-v2.md` (strategic addition; not in the original 14 R-items).
**Worktree:** `/home/xush/.hermes/hermes-agent/.claude/worktrees/thinking-widget-v2/`.
**Related memory:** `reference_tui_facts.md`, `project_tui_audit_perf.md` (P1/P2/P3/P6), `feedback_asyncio_deprecation.md`.

---

## 1. Problem statement

The TUI has no unified boundary for synchronous I/O. Every time an audit adds a perf pass
(`project_tui_audit_perf.md`), another `subprocess.run`/`Popen`/`open()` is found blocking
the event loop. Each fix is ad-hoc `@work(thread=True)` scaffolding. There is no helper, no
validator, no enforcement. Result: regressions are cheap, fixes are expensive, review burden
compounds.

### Cited evidence

From `project_tui_audit_perf.md` and the v2 audit:

| Tag | Site | Symptom |
|---|---|---|
| P2 | `hermes_cli/tui/math_renderer.py:183` — `subprocess.run(cmd, capture_output=True, timeout=15)` | Up to 15 s event-loop freeze when mmdc/npx is slow |
| P3 | `hermes_cli/tui/tool_panel.py:~392` — `FooterPane.on_button_pressed` → `subprocess.Popen([open_cmd, path])` | Button press blocks event loop for spawn |
| P3 | `hermes_cli/tui/tool_panel.py:~1012,~1015` — `action_open_primary` → `subprocess.Popen([*shlex.split(editor), paths[0]])` | `$EDITOR` spawn on event loop, no suspend |
| P3 | `hermes_cli/tui/tool_panel.py:~1077` — `action_open_url` → `subprocess.Popen([open_cmd, url])` | URL spawn on event loop |
| P6 | `hermes_cli/tui/widgets/status_bar.py:~804` — `SourcesBar.on_button_pressed` late-imports `subprocess`, calls `Popen([opener, url])` | Import + spawn on event loop |
| full-audit E2 | Same site — no URL validation; `url` passed straight to `Popen` argv | Shell-metachar URLs are argv-safe (no shell=True), but `javascript:`/`data:` URLs still forwarded to xdg-open which may hand them to a browser that *does* execute them. Not a shell-injection issue, but a dispatch-safety issue. |
| P1 | `hermes_cli/tui/input/_history.py:56` — `with open(_HISTORY_FILE, "a") as f: f.write(...)` on every submit | Sync file I/O on submit; slow on NFS / full disk |
| P2-related | `hermes_cli/tui/_app_utils.py:33` — `open(log_dir / "lag.log", "a")` | Sync append per lag event; ironic for a lag-logger |
| P3-related | `hermes_cli/tui/services/theme.py:~190` (was `_app_theme.py:200`) — `subprocess.run(app._xclip_cmd, ...)` inside `ThemeService.copy_text_with_hint` | Clipboard fallback spawn on event loop |
| P3-related | `hermes_cli/tui/services/context_menu.py:~282` (was `_app_context_menu.py:253`) — `threading.Thread(target=lambda: subprocess.run(...))` in `open_external_url` | Ad-hoc thread, no cancel, no error surface |
| P3-related | `hermes_cli/tui/services/context_menu.py:~298` (was `_app_context_menu.py:273`) — `_open_path_action` → `subprocess.run([opener, target], check=True)` | Wrapped in manual worker; correct pattern but duplicated 4× across codebase |
| E2-related | `hermes_cli/tui/input/widget.py:~135` — `subprocess.run(["xclip", "-selection", "primary", "-o"], ...)` on middle-click paste | Spawn per middle-click; 1 s timeout blocks click handling |
| dep | `hermes_cli/tui/desktop_notify.py:56,62,71,80` — 4× `subprocess.run` (osascript / notify-send / canberra-gtk-play / paplay) | Already launched from worker thread, but duplication of spawn logic |

**Pattern.** Five callers use ad-hoc `@work(thread=True)` or `threading.Thread`; six callers
run `subprocess` straight on the event loop; none validates URLs; none has a shared timeout
or error-surface convention; none is linted.

### Non-subprocess blocking I/O (also in scope, secondary priority)

`grep '\bopen(' hermes_cli/tui/ --include='*.py'` finds 10 call sites. The user-path-hot
ones:

- `input/_history.py:56` — per-submit append to `~/.hermes_history`
- `_app_utils.py:33` — `lag.log` append from `_log_lag()`
- `session_manager.py:62` — `open(self._path, "a+")` with `fcntl.flock` on session create/update (not on the 2-second poll timer; the poll calls `read()` via `self._path.read_text()`)
- `headless_session.py:33` — init-time, one-shot (not hot)
- `tool_panel.py:1248` — `open(tmp_path, "w")` for pbcopy fallback; rare, synchronous OK
- `preview_panel.py:187` — `with path.open("rb") as fb:` for image preview (already in worker)
- `emoji_registry.py:63,154,169,296` — `PILImage.open(path)` for emoji rendering (already
  behind a lazy-load, but multiple callers)
- `widgets/__init__.py:193` — `yaml.safe_load(open(skin_path))` at skin init; not hot
- `kitty_graphics.py:576` — `PILImage.open(path)` (already in worker thread)

Rule of thumb applied below: any `open(...).read()`/`.write()` that *can* touch a file >4 KB
or sit on a possibly-slow FS (homedir, worktree, NFS mount) goes through `safe_read_file` /
`safe_write_file`. The 4 KB threshold is inclusive of `~/.hermes_history` (can grow
unbounded), per-turn lag logs, `sessions.json`, and `output.jsonl`.

---

## 2. Design: `hermes_cli/tui/io_boundary.py`

New module. ~200–300 LOC. Single public import surface; all TUI subprocess/blocking I/O
routed here.

### 2.1 Public API

All public functions take `caller: App | Widget` as their **first positional argument**.
`_resolve_app(caller)` (§2.2) resolves it to the `App` instance for worker dispatch. This
makes the app reference explicit; callers pass `self` regardless of whether they are a Widget
or the App itself.

```
safe_run(caller, cmd, *, timeout, on_success=None, on_error=None, on_timeout=None,
         env=None, cwd=None, input_bytes=None, capture=True) -> Worker | None
```

- `caller: App | Widget` — resolved to App via `_resolve_app`.
- `cmd: list[str]` — argv list, **never** a shell string.
- **`safe_run` must always be called from the event loop.** The worker-dispatch itself
  (`run_worker`) can handle being called from a secondary thread internally, BUT if
  validation fails synchronously (e.g. empty `cmd` list), `on_error(exc, "")` fires
  directly on the calling thread — bypassing `call_from_thread`. If that thread is a worker
  thread, this directly mutates widget state outside the event loop. Always call `safe_run`
  from event-loop callbacks (widget action handlers, `on_mount`, `on_button_pressed`, etc.).
- Validates: non-empty list, all elements are `str`, no `None`, no `shell=`.
  Do NOT add a validation rule that rejects `input_bytes + capture=False`; that combination
  is valid and is used by callers that want to pipe input but discard output (see worker
  section below for how `subprocess.run` handles `input=` implicitly).
- Dispatches via `app.run_worker(fn, thread=True, exclusive=False, group="io_boundary")`.
  The worker's `node` is the `App` instance; `cancel_all(app)` uses group-based cancellation
  (not node-based) so this is safe.
- Inside the worker: `subprocess.run(cmd, timeout=timeout, capture_output=capture, env=env, cwd=cwd, input=input_bytes, check=False)`.
  **Implementation note:** when `input_bytes` is not `None`, `subprocess.run` internally sets
  `stdin=PIPE` regardless of `capture_output`. Do NOT add `stdin=PIPE` explicitly alongside
  `input=input_bytes` — `subprocess.run` does it automatically; adding it explicitly raises
  `ValueError: stdin and input arguments may not both be used`. The `capture=False` +
  `input_bytes` combination is therefore valid and commonly used by callers that want to pipe
  input but discard output.
- Callbacks are scheduled via `app.call_from_thread` after the worker thread completes,
  meaning they **execute on the event loop**. Inside callback bodies, call widget methods
  directly — do NOT wrap them in another `app.call_from_thread(...)` (that raises
  `RuntimeError: must run in a different thread`):
  - `on_success(stdout: str, stderr: str, returncode: int)` on `returncode == 0`. When
    `capture=False`, `result.stdout` and `result.stderr` from `subprocess.run` are `None`
    (not `b""`). The worker must guard: `decoded_stdout = result.stdout.decode('utf-8', errors='replace') if result.stdout else ""` (same for stderr). Callers using `capture=False` must not inspect `stdout`/`stderr` in the callback — they will be empty strings.
  - `on_error(exc: Exception, stderr: str)` on non-zero exit (`exc` is a synthetic
    `subprocess.CalledProcessError(returncode, cmd, output=None, stderr=decoded_stderr.encode('utf-8', errors='replace'))`
    — use `stderr` as a keyword arg so the field is set correctly; passing it as the third
    positional arg would set `.output` instead of `.stderr`) or on `OSError` (`exc` is the
    raw OSError). Note: the `stderr: str` callback arg is the decoded stderr string;
    `exc.stderr` is that same content re-encoded as bytes via `.encode('utf-8', errors='replace')`;
    if subprocess stderr was not valid UTF-8, `exc.stderr` may differ from the raw bytes but
    the `stderr: str` callback arg remains valid. **Callers must use the `stderr: str` arg,
    not `exc.stderr`** — `exc.stderr` is `bytes | None` and accessing it from callback code
    expecting a string is a type error. Tests should assert on the `stderr: str` arg
    directly. The internal implementation decodes raw bytes as
    `result.stderr.decode('utf-8', errors='replace')` before passing to callbacks. **After
    `subprocess.run` returns with `check=False`, the worker thread inspects `result.returncode`.
    If non-zero, it constructs the synthetic `CalledProcessError` and calls
    `_safe_callback(app, on_error, exc, decoded_stderr)`. If zero, it calls
    `_safe_callback(app, on_success, decoded_stdout, decoded_stderr, result.returncode)`.
    This explicit branch is required — `subprocess.run(check=False)` never raises on non-zero
    exit.** Synchronous validation failures (before any worker is spawned) call
    `if on_error: on_error(ValidationError(...), "")` directly — guarded with `if on_error:`
    because `on_error=None` is the default and means silent failure at validation; two
    positional args, empty string for `stderr` — from the event-loop thread (NOT via
    `_safe_callback`).
  - `on_timeout(elapsed_s: float)` on `subprocess.TimeoutExpired`; `on_error` does **NOT**
    fire when `on_timeout` fires. `on_timeout=None` (the default) silently discards the
    timeout event — the subprocess is already terminated; the worker exits cleanly with no
    callback fired. Callers that care about timeouts (e.g., to flash an error hint) must
    supply `on_timeout`.
- **Worker cancellation does NOT kill the subprocess.** Cancelling the returned `Worker`
  (via `w.cancel()` or `cancel_all`) cancels the Textual task wrapping the worker — it does
  not send `SIGTERM` to the subprocess. The subprocess continues running until its natural
  exit or timeout. Callbacks are silently dropped (§6.1 rule 4). Callers that need to kill
  an in-flight subprocess must retain the `subprocess.Popen` handle themselves — `safe_run`
  does not expose it. For that use case, use `safe_edit_cmd` (synchronous, editor takes full
  terminal) or manage `Popen` directly outside `safe_run`.
- **Non-exclusive dispatch**: `safe_run` uses `exclusive=False` — multiple concurrent calls
  are allowed. Callers that want at-most-one semantics (e.g., debounced search, single-click
  open) must manage exclusivity themselves: retain the `Worker` and call `w.cancel()` before
  issuing a new call. `cancel_all(app)` is for shutdown only.
- Returns `Worker | None`. Returns `None` if validation fails synchronously — in that case
  `on_error(ValidationError(...), "")` has already been called **synchronously** before `None`
  is returned. Tests for synchronous validation failure (e.g., T-RUN-05 with an empty cmd
  list) must NOT `await pilot.pause` — the callback has already fired. Callers must not
  `await` the return value — use `await pilot.pause(delay=0.1)` in tests to let the worker
  complete.
- Callers MAY retain the returned `Worker` to cancel a specific in-flight request
  (e.g., user clicks Cancel): `if w := safe_run(...): w.cancel()`. `cancel_all(app)` cancels
  the entire `"io_boundary"` group (for app shutdown). Both are safe to use simultaneously;
  they are not mutually exclusive.

```
safe_open_url(caller, url, *, on_error=None) -> None
```

- `caller: App | Widget` — passed through to `safe_run`.
- Validates via `_validate_url(url)` (§3). On rejection: `if on_error: on_error(ValidationError(...))`
  synchronously (guards `None` — `on_error=None` is valid and means silent failure); no
  worker spawned; returns immediately.
- Resolves opener as a list of strings (argv prefix):
  - macOS (`sys.platform == "darwin"`): `["open"]`
  - Linux: `["xdg-open"]`
  - Windows: `["cmd.exe", "/c", "start", ""]` (the `""` is the window-title arg required by
    `start`; `safe_open_url` appends `url` as the final element, making the full argv
    `["cmd.exe", "/c", "start", "", url]`)
- `on_error` for `safe_open_url` is **one-arg**: `on_error(exc: Exception)`. When calling
  `safe_run` internally, wraps with an adapter: `_err = (lambda exc, _: on_error(exc)) if
  on_error else None; safe_run(caller, [*opener_parts, url], timeout=10, on_error=_err)`.
  Do NOT pass `on_error` directly to `safe_run` — `safe_run` calls it with two args
  `(exc, stderr)`, but `safe_open_url` callers supply one-arg lambdas. Both code paths
  guard `on_error` for `None` independently: the synchronous validation path uses
  `if on_error: on_error(...)` directly; when `on_error=None` is passed to `safe_open_url`,
  `_err=None` is passed to `safe_run` — `safe_run`'s own guards (`if on_error:` at validation
  path and `_safe_callback`'s `if cb is None: return` at worker path) handle `None` correctly.
  When `on_error` is not `None`, the adapter `_err = (lambda exc, _: on_error(exc))` adapts
  the 2-arg `safe_run` contract to the 1-arg `safe_open_url` contract.
- Windows: empty string `""` in `["cmd.exe", "/c", "start", ""]` is a valid `str` element
  and passes `safe_run`'s validation (only `None` and non-`str` elements are rejected).
- No `on_success` parameter — xdg-open/open return immediately without meaningful stdout.
- **Optimistic success pattern**: since there is no `on_success`, callers that want to flash
  a success indicator should do so immediately after `safe_open_url` returns (synchronous,
  same event-loop tick). If `on_error` fires later, its `flash_error()` overwrites the
  optimistic `flash_success()` — this is acceptable UX; no retraction of the success flash
  is needed.

```
safe_edit_cmd(caller, cmd_argv: list[str] | None, path, *, line=None, on_exit=None, on_error=None) -> None
```

- For **terminal** `$EDITOR` launches that need full-terminal ownership (vim/nvim/nano/emacs
  -nw). Not for GUI editors.
- **GUI editor detection**: `_is_gui_editor(cmd_argv) -> bool` checks if the first element
  of `cmd_argv` (the binary name, stripped of path) is in a known GUI set.
  **`_is_gui_editor` must NOT be called with an empty list** — it accesses `cmd_argv[0]` and
  would raise `IndexError`. The Execution order step 3 uses `not cmd_argv or
  _is_gui_editor(cmd_argv)` — Python's short-circuit `or` guarantees `_is_gui_editor` is
  only called when `cmd_argv` is non-empty. Do NOT write `_is_gui_editor(cmd_argv) or not
  cmd_argv` — that reverses the short-circuit and causes IndexError on empty list.
  `{"code", "subl", "atom", "gedit", "kate", "mousepad", "xed", "pluma"}`. If True, falls
  through to `safe_open_url(caller, resolved_path.as_uri(), on_error=on_error)` — GUI
  editors return immediately; using `suspend()` with them would block the TUI until the window
  closes. (Path validation in step 2 of the Execution order runs before this check.)
- Resolves: `cmd_argv = cmd_argv or shlex.split(os.environ.get("EDITOR") or os.environ.get("VISUAL") or "")`.
  Empty → falls through to `safe_open_url(caller, resolved_path.as_uri(), on_error=on_error)`.
  (Path validation in step 2 runs before the empty check.)
- Path validation: `_validate_path(path)` — rejects shell metachars. `resolved_path` is the
  result of `_validate_path`.
- **Note:** the bullets above describe component behaviour; the numbered **Execution order**
  list below is authoritative on call ordering (path validation runs before GUI/empty checks).
- **Not dispatched to a worker.** `safe_edit_cmd` is a **plain `def` (not `async def`)** — it
  blocks the calling coroutine's thread. This is intentional: `App.suspend()` parks the driver.
  `App.suspend()` is a synchronous context manager — wrap with `with`, NOT `async with`
  (there is no `__aenter__` on `App.suspend()` in Textual 8.x; `async with` raises `AttributeError`).
- **Execution order** (must be followed exactly to avoid calling `_is_gui_editor` or checking
  `_suspend_busy` with an unvalidated/non-existent `resolved_path`):
  1. Resolve `cmd_argv`: `cmd_argv = cmd_argv or shlex.split(os.environ.get("EDITOR") or os.environ.get("VISUAL") or "")`.
  2. Call `_validate_path(path)` → `resolved_path`. On failure: `if on_error: on_error(ValidationError(...))`; return.
  3. If `not cmd_argv or _is_gui_editor(cmd_argv)` (short-circuit — `_is_gui_editor` only called when non-empty): `safe_open_url(caller, resolved_path.as_uri(), on_error=on_error)`; return. (`on_error` is passed directly — `safe_open_url`'s `on_error` is also 1-arg, so no adapter is needed at this boundary. `resolved_path` from step 2 is guaranteed to pass `_validate_url`'s `file://` checks: (a) it is absolute — `_validate_path` always returns an absolute `Path` via `resolve(strict=False)`; (b) it contains no `..` — resolved; (c) it contains no forbidden chars — `_validate_path` and `_validate_url` share the same `_FORBIDDEN_PATH_CHARS` constant, so anything accepted by `_validate_path` is accepted by `_validate_url`. This shared constant is defined once in `io_boundary.py` — never duplicate it.)
  4. If `app._suspend_busy`: `if on_error: on_error(SuspendBusyError(...))`; return.
  5. Structured as:
     ```python
     try:
         app._suspend_busy = True  # first line inside try — KI before this leaves flag correctly at False
         argv = [*cmd_argv] + ([f"+{line}"] if line else []) + [str(resolved_path)]
         with app.suspend():
             subprocess.run(argv)
         if on_exit: on_exit()   # OUTSIDE with-block — terminal restored before callback
     except (OSError, subprocess.SubprocessError) as exc:
         if on_error: on_error(exc)
     finally:
         app._suspend_busy = False
     ```
     `on_exit()` is outside the `with app.suspend()` block so the terminal is fully restored
     before the callback fires. The `except` is inside the outer `try` but outside the
     `with app.suspend()` context manager — the suspend context always exits cleanly.
- `on_error(exc: Exception)` — **one arg** (no `stderr` param, unlike `safe_run`). When
  delegating to `safe_open_url` in step 3, pass `on_error` directly:
  `safe_open_url(caller, url, on_error=on_error)`. **No adapter needed** — `safe_open_url`'s
  `on_error` is also 1-arg; `safe_open_url` handles the 1→2-arg adaptation internally when
  calling `safe_run`.
- `on_exit()` called synchronously after `suspend()` exits (step 5 only).
- `line: int | None = None` — if not `None`, prepended as `f"+{line}"` **before** the
  filename in step 5 (vim, nvim, emacs, and nano require `+N` to precede the filename:
  `vim +42 file.py`, NOT `vim file.py +42`). Argv: `[*cmd_argv, f"+{line}", str(resolved_path)]`
  when `line` is not `None`, or `[*cmd_argv, str(resolved_path)]` when `None`.
  Note: not all editors use `+N`; callers that know their editor uses a different flag (e.g.
  `--line N`) should NOT pass `line` and should include the flag in `cmd_argv` directly.

```
safe_read_file(caller, path, *, encoding="utf-8", max_bytes=1_048_576, on_done,
               on_error=None, sandbox_root=None) -> None
safe_write_file(caller, path, data: str | bytes, *, encoding="utf-8", mode="w",
                on_done=None, on_error=None, mkdir_parents=False, sandbox_root=None) -> None
```

- `data: str | bytes` — when `encoding` is non-None (the default), `data` must be `str`;
  when using binary mode (e.g. `mode="wb"`), `data` must be `bytes` and `encoding` should be
  `None`. Passing `bytes` with a non-None `encoding` raises `TypeError` from the underlying
  `f.write()` call — the boundary module does not validate this combination; the worker will
  surface the error via `on_error`.
- `path: str | Path` — either a string or a `pathlib.Path` object. `_validate_path` accepts
  both (see §3.2 signature). Callers may pass module-level `Path` constants (e.g.
  `_HISTORY_FILE`) directly without converting.
- `on_done` is **required** (no default) for `safe_read_file` — you must always handle the
  content. `on_done=None` is **optional** for `safe_write_file` because append/write can be
  fire-and-forget; errors still surface via `on_error` if provided.
- `caller: App | Widget` — resolved for worker dispatch.
- Dispatched via `_dispatch_worker(app, fn)` (the internal helper — see §2.2), which calls
  `app.run_worker(fn, thread=True, exclusive=False, group="io_boundary")`. Reads/writes inside
  the worker thread.
- `on_done(content: str | bytes)` / `on_done(bytes_written: int)` via `app.call_from_thread`.
  For `safe_read_file`: when `encoding="utf-8"` (default), `content` is `str`; when
  `encoding=None`, the file is read in binary mode and `content` is `bytes`. `on_done`
  callback must handle the type it requested.
- `on_error(exc: Exception)` — **one arg** (no `stderr` — file I/O has no stderr concept).
  Called via `_safe_callback` for runtime I/O errors inside the worker (e.g. `OSError`,
  `FileTooLargeError`). Called synchronously (directly, not via `_safe_callback`) for
  path-validation failures that are detected before the worker is spawned.
  **All `on_error(exc)` call sites in the implementation must guard with `if on_error:` before
  calling** — `on_error=None` is the default and means silent failure. Never call
  `on_error(exc)` directly without this guard.
- Path validation: reject `..` traversal when caller passes `sandbox_root`; reject shell
  metachars in path components when writing (reads accept arbitrary paths; an OSError on
  missing/unreadable file surfaces via `on_error`).
- `safe_write_file` adds a `mkdir_parents: bool = False` parameter. When `True`, the worker
  thread calls `path.parent.mkdir(parents=True, exist_ok=True)` before writing. Required for
  `_HISTORY_FILE` (parent may not exist on first run). Callers that know the parent exists
  omit this. **`safe_write_file` must pass its own `mkdir_parents` value directly to
  `_validate_path`:** call `_validate_path(path, for_write=True, sandbox_root=sandbox_root, mkdir_parents=mkdir_parents)` — never call `_validate_path(path, for_write=True, sandbox_root=sandbox_root)` alone, as that would run the parent-existence check even when `mkdir_parents=True` is requested. Failing to thread this arg would cause `_validate_path` to reject valid `safe_write_file(mkdir_parents=True)` calls (see §3.2).
- `safe_write_file` with `sandbox_root=None` (the default) does NOT validate symlink targets.
  Callers handling user-editable paths on a shared filesystem should pass `sandbox_root` to
  reject symlinks whose resolved target escapes the root. **When `mkdir_parents=True`:**
  symlink-target validation still applies to the resolved final path; it does NOT apply to
  intermediate parent directories created by `mkdir(parents=True, exist_ok=True)` — parent
  dirs are created with default permissions and their symlink targets are not checked. This is
  intentional: `mkdir(parents=True, exist_ok=True)` is safe (no TOCTOU risk for directory
  creation). If a caller needs strict intermediate-parent-symlink validation, they must
  pre-validate and pre-create the parents before calling `safe_write_file`.
- `max_bytes` guard on read: `if on_error: on_error(FileTooLargeError(...))` if file exceeds
  limit — null guard required here too.

### 2.2 Internal helpers

- `_resolve_app(caller: App | Widget) -> App` — returns `caller` if it is an `App` instance;
  returns `caller.app` otherwise. Raises `TypeError` at call time if `caller` is neither.
- `_dispatch_worker(app, fn)` — thin wrapper around
  `app.run_worker(fn, thread=True, exclusive=False, group="io_boundary")`.
  **Always calls `app.run_worker(...)`, never `caller.run_worker(...)` (even when `caller`
  is a Widget).** This ensures all workers are registered under the App node so
  `cancel_group(app, "io_boundary")` cancels all of them. If called on a Widget node instead,
  `cancel_group(app, ...)` would miss those workers.
  Workers are grouped as `"io_boundary"` so `cancel_all(app)` terminates them in bulk via
  `app.workers.cancel_group(app, "io_boundary")` — `cancel_group` takes two args:
  `(node: DOMNode, group: str)`. Node-level cancellation is not used; only group cancellation
  is exposed. See §6.2 for signature verification note.
- `_safe_callback(app, cb, *args)` — implementation:
  ```python
  if cb is None: return
  try:
      app.call_from_thread(cb, *args)
  except RuntimeError:
      raise  # called from the event loop thread — programming bug, must not be swallowed
  except Exception:
      pass  # silently swallow broken callback logic — logging would risk feedback loops
  ```
  **Must only be called from inside a worker thread.** Textual 8.x's `call_from_thread`
  raises `RuntimeError` when called from the same thread as the app (the event loop thread).
  This is the correct safeguard: if `_safe_callback` is accidentally called from the event
  loop (a bug), `RuntimeError` propagates rather than silently corrupting widget state.
  `except RuntimeError: raise` must appear BEFORE `except Exception` because `RuntimeError`
  is an `Exception` subclass — the general clause would otherwise swallow it. Note: §2.1
  and §6.1 also reference this: "do NOT wrap in another `call_from_thread(...)` (that raises
  `RuntimeError`)" — this is the same mechanism. Synchronous validation-failure paths (before
  any worker is spawned) call
  `on_error(...)` directly — NOT via `_safe_callback` — because the caller is already on the
  event loop. The arity matches the function: `safe_run` passes two args `on_error(exc, "")`;
  `safe_open_url`, `safe_edit_cmd`, `safe_read_file`, and `safe_write_file` pass one arg
  `on_error(exc)`. Never call a file-helper's `on_error` with a second positional arg.

### 2.3 Errors

One exception hierarchy in the module:

- `IOBoundaryError` (base)
  - `ValidationError` — URL / path rejected
  - `SuspendBusyError` — suspend requested but busy (TTE / editor already active)
  - `FileTooLargeError` — read exceeds `max_bytes`
  - `SpawnError` — **dead code in Phase A and Phase B**. Raw `OSError` from `subprocess.run`
    is passed directly to `on_error`; `SpawnError` is never instantiated. It is reserved for
    a possible Phase C+ change where callers need to distinguish spawn failure from validation
    error — but that change is NOT in scope for this spec. Do NOT wrap raw `OSError` in
    `SpawnError` in this implementation. If Phase C+ never comes, delete `SpawnError` rather
    than leaving it as permanent dead code.

All errors carry a `.reason: str` for flash display. Nothing propagates to the event loop;
every public API funnels errors through `on_error(exc)` callbacks.

---

## 3. URL & path validation

### 3.1 `_validate_url(url: str, *, sandbox_root: Path | None = None) -> str`

- Strip leading/trailing whitespace.
- Parse with `urllib.parse.urlparse`.
- Scheme must be one of: `http`, `https`, `file`, `mailto`. (No `ftp` — too rare to justify;
  no `ssh://` — reserved for future "clone in new tab" feature and needs its own dispatch.)
- **Reject**: `javascript:`, `data:`, `vbscript:`, `about:`, `chrome:`, `view-source:`,
  empty scheme, any scheme not in allowlist.
- For `file://`: path component must be absolute, must not contain shell-unsafe characters
  (defined as `_FORBIDDEN_PATH_CHARS = {';', '|', '&', '$', '`', '\n', '\r', '\x00'}` — the
  same constant used by `_validate_path` in §3.2, ensuring `_validate_path` output always
  passes `_validate_url`). `urlparse` does NOT normalize `..` in paths (see §10 gotcha) —
  after the forbidden-char check, call `Path(parsed.path).resolve(strict=False)` on the path
  component and substitute the resolved path back into the URL before returning. This converts
  `/etc/../etc/passwd` → `/etc/passwd` and ensures the returned URL is fully normalized.
  Optional `sandbox_root` arg rejects paths outside the root (applied after resolve).
  **Forbidden-char checks apply only to `file://` path components, not to `http`/`https`
  path components** — `;` in an `https://` URL path is a valid path-parameter separator
  (RFC 3986) and poses no shell injection risk since `safe_run` never uses `shell=True`.
- For `mailto:`: simple regex `^mailto:[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(\?.*)?$`.
- Return the canonicalized URL as a `str`, reconstructed via
  `urllib.parse.urlunparse(parsed._replace(path=str(Path(parsed.path).resolve(strict=False))))`
  for `file://` URLs — replace ONLY the path component; keep `scheme`, `netloc`, `params`,
  `query`, `fragment` from the validated parse. For non-`file://` URLs, return
  `urllib.parse.urlunparse(parsed)` without path modification. Do NOT use string
  concatenation (loses netloc/scheme) and do NOT return a raw `ParseResult` (causes
  `TypeError` when appended to an argv list).
- On reject: raise `ValidationError(reason=...)`.

### 3.2 `_validate_path(path: str | Path, *, for_write: bool = False, sandbox_root: Path | None = None, mkdir_parents: bool = False) -> Path`

- `Path(str(path)).expanduser().resolve(strict=False)` — always pass `strict=False` explicitly (do NOT use `strict=True`;
  that raises `FileNotFoundError` for paths that don't yet exist, which would incorrectly
  reject valid `safe_write_file` targets when `mkdir_parents=True`).
- Reject if any component contains a character in `_FORBIDDEN_PATH_CHARS = {';', '|', '&', '$', '`', '\n', '\r', '\x00'}`.
  This constant is defined once in `io_boundary.py` and shared with `_validate_url` (§3.1).
- Reject if `sandbox_root` set and `resolved` is not relative to it.
- For writes (`for_write=True`): parent must be writable **if it exists**; reject if resolved
  path points to a symlink whose target is outside `sandbox_root`. **Exception:** when
  `mkdir_parents=True` is passed to `safe_write_file`, `_validate_path` is called without the
  parent-existence check — only path-component character validation and `sandbox_root` check
  apply. Parent creation happens inside the worker thread before the write (via
  `path.parent.mkdir(parents=True, exist_ok=True)`). This avoids rejecting the very case
  `mkdir_parents=True` is designed for (e.g. `_HISTORY_FILE` whose parent may not yet exist).
- For reads (`for_write=False`): `sandbox_root` rejects paths outside the root via
  `is_relative_to` check on `resolved`, but symlink targets are **not** validated — read-only
  access to symlink targets is acceptable. A missing or unreadable file surfaces via `on_error`
  as an `OSError` at read time.
- Return the resolved `Path`.

### 3.3 Unit tests for validator (§7 gives overall test plan; these are the URL/path ones)

Table of `(input, expected)` cases:

- `"https://example.com"` → accepts
- `"http://example.com/path?q=1"` → accepts
- `"file:///home/x/foo.txt"` → accepts
- `"mailto:a@b.co"` → accepts
- `"javascript:alert(1)"` → rejects with `ValidationError("scheme not allowed")`
- `"data:text/html,<script>"` → rejects
- `"ftp://foo"` → rejects
- `""` → rejects
- `" https://foo "` → accepts (stripped)
- `"https://example.com; rm -rf /"` → accepts (urlparse puts `;` in the `netloc` field —
  `netloc='example.com; rm -rf '`, `path='/'`; forbidden-char checks apply only to `file://`
  path components; `https://` netloc/path are not subject to forbidden-char validation; `safe_run`
  argv never touches a shell so there is no injection risk regardless)
- `"file:///etc/../etc/passwd"` → **accepts**, returns `"file:///etc/passwd"` (resolved via
  `Path(...).resolve(strict=False)` per §3.1; `..` is normalized out, not rejected)
- `"/tmp/foo.txt"` (no scheme) → treated as path, not URL; `_validate_url` rejects; caller
  should use `safe_open_url(caller, Path(path).resolve().as_uri())` instead
- Path `"/tmp/foo; rm -rf /"` → rejects
- Path `"/tmp/foo\nbar"` → rejects (newline)
- Path `"~/notes.md"` with `sandbox_root=Path("/home/user")` → accepts, resolved
- Path `"../../../etc/passwd"` with `sandbox_root=Path("/home/user/proj")` → rejects

---

## 4. Enforcement: boundary test (option c)

Chose option (c) — **pytest boundary test** — over ruff custom rule or pre-commit hook:

- Ruff custom rule requires a `ruff_plugin` or AST rewrite in an existing custom checker
  setup; repo has neither.
- Pre-commit hook works but runs outside CI and can be bypassed with `git commit --no-verify`
  (which the user's global CLAUDE.md explicitly warns against but tests are harder to bypass).
- Pytest boundary test runs in existing CI, fails the build, is trivially skippable with
  `# allow-sync-io: <reason>` comment, and is one file with no new tooling.

### 4.1 Test shape (`tests/tui/test_io_boundary.py`)

The scanner is implemented as a **named module-level function**:
`scan_sync_io(paths: Iterable[Path]) -> list[tuple[Path, int, str]]` — returns `(file, lineno, call_name)` for each unexempted violation found. T-BOUND-01a calls it with the full TUI glob; T-BOUND-01b calls it with `[tmp_path / "synthetic.py"]`. This separation is required: without a named function, T-BOUND-01b cannot call the scanner on a controlled test file independently of the real TUI directory scan.

One test walks `hermes_cli/tui/**/*.py` with `ast.parse`. For each file:

- **Skip** `io_boundary.py` itself (it's the sanctioned site).
- Skip `desktop_notify.py` during Phase A and Phase B (its `subprocess.run` calls run inside
  a daemon thread spawned by `notify()`; they are off the event loop and safe pending
  migration; see Phase B step 9). **The skip is removed in Phase B step 9** — after
  migration, `desktop_notify.py` must pass the boundary test like all other modules.
- For every other file, for every `Call` node whose `.func` resolves to:
  - `subprocess.run`, `subprocess.Popen`, `subprocess.call`, `subprocess.check_output`,
    `subprocess.check_call`
  - `os.system`, `os.popen`, `os.exec*` (except `os.execvp` — session switch contract)
  - `open(...)` — matched as `ast.Call` where `.func` is `ast.Name(id="open")` (catches the
    builtin). **Including** when `open()` is the context expression of a `with` statement
    (i.e., `with open(path) as f:` is flagged). For attribute-style opens: match
    `ast.Attribute(attr="open")` ONLY for these three receiver patterns (all other
    `obj.open(...)` forms are excluded to avoid false positives):
    1. `ast.Name(id="io")` — catches `io.open(...)`
    2. `ast.Call(func=ast.Name(id="Path"))` — catches `Path(...).open(...)`
       (when `from pathlib import Path`)
    3. `ast.Call(func=ast.Attribute(attr="Path", value=ast.Name(id="pathlib")))` — catches
       `pathlib.Path(...).open(...)`. Check (where `receiver` = `ast.Attribute(attr="open").value`):
       ```python
       isinstance(receiver, ast.Call) and
       isinstance(receiver.func, ast.Attribute) and
       receiver.func.attr == "Path" and
       isinstance(receiver.func.value, ast.Name) and
       receiver.func.value.id == "pathlib"
       ```
    Do NOT match arbitrary `obj.open(...)` — `ZipFile.open`,
    `tarfile.TarFile.open`, `PILImage.open`, `sqlite3.Connection.cursor` etc. are not file I/O
    in the same sense and produce false positives. Those callers add `# allow-sync-io:` if they
    appear in the TUI tree.
    **Aliased subprocess imports are NOT caught**: `import subprocess as _sp` followed by
    `_sp.run(...)` bypasses the scanner entirely — the receiver is `ast.Name(id="_sp")`, not
    `ast.Name(id="subprocess")`. This codebase uses `import subprocess as _sp` in `app.py`
    (line 947) and `services/sessions.py` (several inline local imports). Pre-step 0 must
    manually verify these sites via `grep -rn "import subprocess as\|_sp\." hermes_cli/tui/`
    and confirm each is either exempted or migrated. These sites cannot be automatically
    tracked by T-BOUND-01a.

    **Scope limitation:** `path_variable.open(...)` where `path_variable` is a pre-existing
    `Path` variable (not inline-constructed) will NOT be caught by the AST rule above —
    arbitrary `obj.open()` is excluded to avoid false positives. This also applies to chained
    forms like `Path(...).parent.open(...)` — the intermediate `.parent` attribute access
    breaks the inline-constructed pattern and makes it a false-negative. Similarly,
    `from pathlib import Path as P` (aliased import) followed by `P(...).open(...)` is NOT
    caught — the scanner only checks for `ast.Name(id="Path")` (literal name "Path") and
    `ast.Name(id="pathlib")`. Aliases bypass both checks. Sites such as `preview_panel.py:187`
    (`path.open("rb")`) are **NOT flagged by the scanner** (excluded pattern). Pre-step 0 adds
    `# allow-sync-io:` comments at these sites as documentation that they were consciously
    reviewed — the comment is informational, not required for the scanner. The boundary test is
    not exhaustive for this pattern; pre-step 0 covers these sites upfront via code review.
    Document the `Path(...).parent.open(...)` and aliased-import false-negative limitations in
    the scanner's docstring. No structural exemption for the matched patterns — every matched
    call needs either migration or a `# allow-sync-io:` comment. `tempfile.NamedTemporaryFile`
    is NOT matched and is not flagged; `tool_panel.py:1248` uses literal `open(tmp_path, "w")`
    with its own `# allow-sync-io:` comment.
- Search `[lineno-2, lineno+2]` (five lines total: two above, the call line, two below) for
  `# allow-sync-io: <reason>`. The call-line check handles inline end-of-line comments
  (`subprocess.run(...) # allow-sync-io: reason`); the two-line lookback handles comments on a
  preceding `if`/`with` line; the two-line look-ahead handles comments on continuation lines of
  multi-line calls (e.g., a `timeout=15  # allow-sync-io: reason` line inside a
  multi-line `subprocess.run(` call whose opening `lineno` is above).
- If no allow comment, record `(file, lineno, call_name, reason=None)`.
- Assert the collected list is empty; fail with a formatted report listing each violation.

### 4.2 Opt-out comment

- Form: `# allow-sync-io: <human reason>` on the same line as the call, up to two lines
  above it, OR up to two lines below it (for multi-line call continuations where the comment
  appears on a continuation line, e.g. `timeout=15  # allow-sync-io: reason` inside a
  multi-line `subprocess.run(` call). Consistent with §4.1's `[lineno-2, lineno+2]` window.
- Must have a reason string (>= 3 chars after stripping leading/trailing whitespace). The
  reason is extracted as everything after the colon, stripped: `# allow-sync-io: ok` has
  reason `'ok'` (2 chars — rejected). `# allow-sync-io:` has reason `''` (0 chars — rejected).
  `# allow-sync-io: yes` has reason `'yes'` (3 chars — accepted).
- Reason is surfaced in the test failure output so reviewers see why it was allowed.

### 4.3 Phase-gated strictness

- **Phase A (warning-only)**: test records violations but does not fail. Prints a warning
  with the list. Used during the migration phase so CI stays green while call sites are
  rewritten.
- **Phase C (hard-fail)**: `test_no_sync_io` (T-BOUND-02) asserts `len(violations) == 0`.
  Flipped in one commit after all call sites migrated.

**T-BOUND-02 (`test_no_sync_io`) is written in Phase A** — implemented with
`@pytest.mark.skipif(not os.environ.get("HERMES_IO_BOUNDARY_STRICT"), reason="strict mode only")`.
This allows local hard-fail testing before Phase C. In Phase C, the `skipif` marker is
removed (one-line commit). T-BOUND-01a and T-BOUND-01b are always-run smoke/injection tests.

Flag: env var `HERMES_IO_BOUNDARY_STRICT=1` enables T-BOUND-02's hard-fail locally before
Phase C. T-BOUND-01a (smoke test) is always pass-through regardless of this env var.

---

## 5. Migration map

Each row: call site → helper → replacement *pattern* (not code).

| File:Line | Current | Helper | Pattern |
|---|---|---|---|
| `math_renderer.py:183` (called from `code_blocks.py` via bare `threading.Thread`) | `subprocess.run([mmdc, ...], timeout=15)` | `safe_run` | `render_mermaid(code)` is a standalone function that builds the full `cmd` list internally (resolves mmdc/npx path, creates two NamedTemporaryFiles: one `.mmd` input and one `.png` output). The widget does not have access to `cmd` or either temp path. Migration requires splitting `render_mermaid` into one setup function: `_build_mermaid_cmd(code) -> tuple[list[str], Path, Path] | None` — returns `(cmd, mmd_tmp_path, png_tmp_path)`. Creates both temp files with `tempfile.NamedTemporaryFile(suffix='.mmd'/.png', delete=False)`, writes `code` to the `.mmd` file, closes both handles before returning (so subprocess can write to `png_tmp_path` on all platforms including Windows). Returns `None` **only when both mmdc AND npx are unavailable** — `_build_mermaid_cmd` tries mmdc first, then falls back to `npx mmdc`; if either resolves to an executable, a cmd list is returned. **There is NO second `safe_read_file` worker** — `_on_mermaid_rendered` takes a `Path | None`, not bytes; passing bytes (from `encoding=None`) would be a type error. The `on_success` callback passes `png_tmp` (the Path) directly. `_cleanup_tmps = lambda m, p: (m.unlink(missing_ok=True), p.unlink(missing_ok=True))` — define as a nested helper inside the migrated method body (not as a module-level function). Migration callbacks: `on_success=lambda out, err, rc: (self._on_mermaid_rendered(png_tmp), mmd_tmp.unlink(missing_ok=True))` — passes the Path to `_on_mermaid_rendered`; cleans up `mmd_tmp` (already read by mmdc); `png_tmp` is NOT deleted here because InlineImage needs the file on disk when mounting. `on_error=lambda exc, err: (self._on_mermaid_rendered(None), _cleanup_tmps(mmd_tmp, png_tmp))` — `None` triggers fallback to `_render_syntax` in the existing `_on_mermaid_rendered` logic. There is NO `_on_mermaid_failed` method — this method does not exist; do not create it; use `_on_mermaid_rendered(None)` for all failure paths (it already handles `None` by calling `_render_syntax`). `on_timeout=lambda elapsed: (self._on_mermaid_rendered(None), _cleanup_tmps(mmd_tmp, png_tmp))`. `png_tmp` is cleaned by the OS (NamedTemporaryFile with `delete=False`) — same behavior as the current implementation. Bare `threading.Thread` in `code_blocks.py` deleted. Phase B step 1 covers this. |
| `tool_panel.py:392` `FooterPane.on_button_pressed` | `subprocess.Popen([open_cmd, path])` | `safe_open_url` | `safe_open_url(self, Path(path).resolve().as_uri(), on_error=lambda exc: self.parent._flash_header(f"open failed: {getattr(exc, 'reason', str(exc))}", tone="error"))` — use `Path.resolve().as_uri()` for cross-platform `file://` URI construction; use `getattr(exc, 'reason', str(exc))` because `on_error` may receive an `OSError` (no `.reason` attr) or an `IOBoundaryError` (has `.reason` attr). |
| `tool_panel.py:~1012` `action_open_primary` (editor branch) | `subprocess.Popen([*shlex.split(editor), paths[0]])` | `safe_edit_cmd` | `safe_edit_cmd(self, shlex.split(editor), paths[0], on_exit=lambda: self._flash_header("closed"), on_error=lambda exc: self._flash_header(f"editor failed: {getattr(exc, 'reason', str(exc))}", tone="error"))` — also switches to `suspend()`-based launch, which is a **UX change**: editor takes over the terminal properly instead of spawning in the background. Note: the first branch of `action_open_primary` calls `self.app._open_path_action(header, ...)` which delegates to `ContextMenuService.open_path_action` — also migrated in Phase B step 5; after that migration, this indirect path is also clean. |
| `tool_panel.py:1015` `action_open_primary` (xdg-open branch) | `subprocess.Popen([open_cmd, paths[0]])` | `safe_open_url` | `safe_open_url(self, Path(paths[0]).resolve().as_uri())` |
| `tool_panel.py:1077` `action_open_url` | `subprocess.Popen([open_cmd, url])` | `safe_open_url` | `safe_open_url(self, url, on_error=lambda exc: self._flash_header(f"open failed: {getattr(exc, 'reason', str(exc))}"))` |
| `widgets/status_bar.py:804` `SourcesBar.on_button_pressed` | `subprocess.Popen([opener, url])` | `safe_open_url` | `safe_open_url(self, url, on_error=lambda exc: self.app._svc_theme.set_status_error(f"open failed: {getattr(exc, 'reason', str(exc))}") if self.is_mounted else None)`; adds URL validation that didn't exist. `on_error` is required here — without it, invalid URLs (e.g. malformed citations) fail silently with no user feedback. Notes: `FeedbackService` (on `self.app.feedback`) has no `flash_error` method — only `flash(channel, message, ...)`. `ToolHeaderBar.flash_error()` exists but is zero-arg and `SourcesBar` has no associated `ToolHeaderBar`. Use `self.app._svc_theme.set_status_error(msg)` which accepts a message string. |
| `services/context_menu.py:~282` `open_external_url` (was `_app_context_menu.py:253`) | `threading.Thread(target=lambda: subprocess.run([opener, url]))` | `safe_open_url` | Delete the thread wrapper; call `safe_open_url(self.app, url)` directly. `self.app` (not `self`) because `ContextMenuService` is not a Widget — `_resolve_app` requires an `App | Widget`; services must pass `self.app`. Services access the app via `self.app` — the `app` attribute is set during `HermesApp.__init__` when services are instantiated (per R4 services refactor pattern: `self._svc_context = ContextMenuService(self)`). |
| `services/context_menu.py:~298` `open_path_action` (was `_app_context_menu.py:273`) | `subprocess.run([opener, target], check=True)` inside a manually-spawned worker thread | `safe_open_url` | `open_path_action(self, header, path, opener, folder)` already has `header` and `folder` as parameters. Migration: (1) set `target = str(Path(path).parent) if folder else path` (the existing folder-branch logic, replicated verbatim); (2) call `safe_open_url(self.app, Path(target).resolve().as_uri(), on_error=(lambda exc, h=header: h.flash_error() if h.is_mounted else None) if header is not None else None)`, (3) immediately after `safe_open_url` returns, call `if header is not None: header.flash_success()` (per §2.1 optimistic success pattern). **`header` is already a function parameter — capture in lambda as `h=header` to avoid late-binding.** **`header is not None` guard is required** — the current code guards all `header.*` calls with `if header is not None:` at multiple points; `header=None` is a valid call. Note: `ToolHeaderBar.flash_error()` takes ZERO args (signature `def flash_error(self) -> None` — no message). The error detail is not surfaced by `flash_error`; that is acceptable UX (the optimistic flash already told the user something happened). `safe_open_url` has no `on_success` — the optimistic `flash_success()` on the same tick is the success signal. No `_pulse_start`/`_pulse_stop`; no worker thread; no `call_from_thread` in caller code. **`opener` param becomes dead after migration**: `safe_open_url` resolves the system opener internally — the `opener` param passed by callers is no longer used. Leave it in the signature to avoid breaking callers; add a `# noqa: ARG002` comment if linting flags it. **Sync-validation-failure ordering edge case**: if `_validate_url` rejects the URI synchronously (e.g. bad path chars) inside `safe_open_url`, `on_error` fires before `safe_open_url` returns, and then `flash_success()` is called immediately after — overwriting the error flash on the same tick. To avoid this: set a `_err_fired = False` closure flag in `on_error` and guard `flash_success()` with `if not _err_fired`. For the common happy path (valid `file://` URI from a resolved path), validation succeeds and this edge case does not arise; callers that never pass invalid paths may omit the flag for simplicity. |
| `services/theme.py:~190` `ThemeService.copy_text_with_hint` xclip fallback (was `_app_theme.py:200`) | `subprocess.run(app._xclip_cmd, input=text.encode(), timeout=2)` | `safe_run` | `safe_run(self.app, app._xclip_cmd, timeout=2, input_bytes=text.encode(), on_success=lambda o, e, rc: self.flash_hint(f"⎘  {len(text)} chars copied", 1.2), on_error=lambda exc, e: self.set_status_error("copy failed", auto_clear_s=10.0))`. Notes: (1) `app = self.app`; (2) `_xclip_cmd` is on the App instance (not on ThemeService — `self._xclip_cmd` would raise `AttributeError`); (3) use `self.flash_hint(...)` not `self._flash_hint(...)` (no underscore since R4); (4) `self.set_status_error(...)` is the correct ThemeService method — NOT `feedback.flash_error` which does NOT accept a message arg; (5) callbacks execute on event loop — call service methods directly, no `call_from_thread`. Flash hint delayed by one event-loop tick, acceptable. |
| `input/widget.py:~135` middle-click paste via xclip | `subprocess.run(["xclip", "-selection", "primary", "-o"], timeout=1)` | `safe_run` | `safe_run(self, ["xclip", "-selection", "primary", "-o"], timeout=1, on_success=lambda out, err, rc: self.insert(out) if (self.is_mounted and out) else None)`. Callback executes on event loop — call `self.insert(out)` directly, no `call_from_thread`. `is_mounted` guard required (§6.1 rule 2); `and out` guard prevents inserting an empty string when no primary selection exists (xclip returns rc=0 with empty stdout if no selection is set). Click handler returns immediately; paste appears one tick later. |
| `input/_history.py:56` append | `with open(_HISTORY_FILE, "a") as f:` | `safe_write_file` | The `open` is inside `_HistoryMixin._save_to_history` (line 42 — an **instance method** on `_HistoryMixin`, not a module-level function). `HermesInput` inherits `_HistoryMixin`, so `self` is already a Widget and is in scope. **No structural refactor required for `self`-availability** — `self` is already the `HermesInput` widget. Replace the `open(...)` call with `safe_write_file(self, _HISTORY_FILE, entry_text, mode="a", mkdir_parents=True)` where `entry_text` is the fully-formatted history entry string. The exact formula matching the existing write logic:
  `entry_text = "\n" + "".join(f"+{line}\n" for line in text.split("\n"))`
  This replicates the two-statement write: `f.write("\n")` + `for line in text.split("\n"): f.write(f"+{line}\n")`. `mkdir_parents=True` replaces the existing `_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)` pre-call. Fire-and-forget (`on_done=None`). |
| `_app_utils.py:33` lag.log append | `with open(log_dir / "lag.log", "a") as f:` | **keeps sync** | `_log_lag` is a **module-level function** with no `self`, no app reference. `safe_write_file` requires a `caller: App | Widget`. `_app_utils.py` survived R4 because it contains module-level helpers (`_CPYTHON_FAST_PATH`, `_log_lag`, `_run_effect_sync`) that are not mixin logic and have no natural service home — they are utility functions called from multiple services and must remain module-level. Exemption comment added in Phase B pre-step 0. See pre-step 0 for the required try/except verification. |
| `session_manager.py:62` sessions.json write | `open(self._path, "a+")` with `fcntl.flock` | **keeps sync** | `SessionIndex.write()` — called on session create/update (not on the 2-second poll timer; `poll_session_index` calls `get_sessions() → read()` which uses `self._path.read_text()`, no `open()`). The write path runs on the event loop. Add `# allow-sync-io: flock-locked write on event loop — <0.1ms on local FS; NFS risk accepted; worker migration deferred to separate PR` in pre-step 0 (Phase B). **Worker migration is NOT in scope for this spec** — schedule as a separate session-manager refactor PR after RX2 ships. |
| `session_manager.py` `_verify_cmdline` `ps -p` lookup | `subprocess.run(["ps", "-p", ...], timeout=2)` | **exemption** | `_verify_cmdline` is called only by `is_alive()` → `get_orphans()`. **`get_orphans()` has zero external callers** — it is dead code not wired into any live code path (not called from `poll_session_index`, `poll_state_until_pid`, or elsewhere). Therefore `_verify_cmdline` is currently unreachable from any live call path. **Directive:** add `# allow-sync-io: dead code — get_orphans() has no external callers; _verify_cmdline is unreachable; revisit if get_orphans() is wired up` at the `_verify_cmdline` call site inside `is_alive()`. Do NOT add a worker-context claim that isn't true. If `get_orphans()` is ever wired to a live code path in a worker context, verify the calling context at that time and update the comment accordingly. |
| `services/bash_service.py:68` | `subprocess.Popen(args, ...)` inside `BashService._exec_sync` | **keeps sync** | `_exec_sync` is documented as "runs inside @work(thread=True, group='bash')" — off event loop by design. It holds a live `Popen` handle for streaming stdout; cannot use `safe_run` (one-shot). Exemption: `# allow-sync-io: long-lived Popen in @work(thread=True, group='bash'), off event loop`. Added in pre-step 0. |
| `headless_session.py:33,101` | init-time and one-shot subprocess | **keeps sync** | `# allow-sync-io: init-time, one-shot, no event loop running` — `HeadlessSession` runs in a separate process; event loop isn't live. |
| `media_player.py:45,108,124,263` mpv spawn + probe | mix of `Popen` and `run` | **exemption** | Media player holds a live `Popen` handle (for pause/seek/kill). **Cannot** use `safe_run` — it's one-shot. Exempt: `# allow-sync-io: long-lived mpv handle, managed lifecycle`. Spawn is already in a worker. |
| `desktop_notify.py:56,62,71,80` | `subprocess.run` for osascript/notify-send/canberra-gtk-play/paplay | Keeps as-is in Phase A | `notify()` is called from the event loop (via `_maybe_notify` on a lifecycle hook), but it immediately spawns a daemon thread (`_run()`) where the four `subprocess.run` calls execute — so the blocking calls are off the event loop. However they duplicate spawn logic and lack a consistent error-surface; Phase B step 9 migrates them to `safe_run`. `notify()` must accept a `caller: App \| Widget` parameter to pass to `safe_run`. |
| `perf.py:45` `xdotool key` | `subprocess.run(['xdotool', 'key', '--clearmodifiers', 'a'])` | **exemption** | `# allow-sync-io: perf test harness, manual invocation only`. Added in pre-step 0. |
| `workspace_tracker.py:287,297` git commands | `subprocess.check_output(["git", "..."], timeout=...)` | exemption | `workspace_tracker.py` docstring and `_GitRunner` docstring both state "Must be called from a worker thread." These calls are already off the event loop. **Do NOT use `safe_run` from inside a worker** — spawning a nested worker from a worker thread adds scheduling complexity: the nested worker's `call_from_thread` callbacks fire on the event loop, but their ordering relative to the outer worker's completion is undefined; this makes error handling and cleanup logic hard to reason about. Use direct `subprocess.run` in the already-off-event-loop context instead. Correct action: add `# allow-sync-io: dispatched from @work worker thread, not event loop` at each site. |
| `emoji_registry.py:63,154,169,296`; `kitty_graphics.py:576`; `preview_panel.py:187` `PILImage.open(...)` | `PILImage.open(path)` (not Python `open()`) | **exemption** | These already run in worker threads. `PILImage.open()` returns a PIL Image object — migrating to `safe_read_file` (which returns bytes/str) would be architecturally wrong. Add `# allow-sync-io: already in worker thread, PILImage.open is not event-loop-blocking` at each site. Added in pre-step 0. |
| `widgets/__init__.py:193` skin YAML load | `yaml.safe_load(open(skin_path))` | keeps sync | `# allow-sync-io: skin init, one-shot at startup` — startup is allowed to block. |
| `tool_panel.py:1248` tmp_path write | `open(tmp_path, "w")` | keeps sync | `# allow-sync-io: tempfile under 4KB, fallback path for pbcopy` |

### Cannot easily migrate (explicit exemptions)

- **`$EDITOR` launch** (`tool_panel.py:1012`): requires full-terminal ownership via
  `App.suspend()`. `safe_edit_cmd` handles this, but the suspend contract means the app's
  rendering freezes during editor life. Unchanged UX is actually a *regression fix* —
  today's `Popen` leaves the editor fighting the TUI for the terminal.
- **`os.execvp` at session switch** (`services/sessions.py`): intentional event-loop exit via
  `self.app.exit(callback=lambda: os.execvp(...))`. Allowed via exemption.
- **`fcntl.flock` round-trip** (`session_manager.py:62`): atomicity requirement binds the
  open/read/write to one thread. Allowed.
- **Init-time file reads**: `widgets/__init__.py` skin loader, `headless_session.py` state
  file init, `math_renderer` importer probes. Allowed.
- **Long-lived processes**: `media_player.py` mpv handle. Needs its own manager, not
  `safe_run`.

---

## 6. Thread safety contract

All helpers internally follow the same pattern. Consumers must follow this too when they
hand-roll a worker (e.g. media player).

### 6.1 Callback rules

1. **Inside the worker thread body** (code executing before the callback is dispatched):
   never touch widget attributes directly — always schedule mutations via the helper's
   callback parameters or `_safe_callback`. The helpers manage the event-loop transition
   internally.
2. **Widget may have unmounted** by the time callback fires. Every callback body dispatched
   via `_safe_callback` (worker path) that touches `self.*` must start with
   `if not self.is_mounted: return`. **This guard is NOT required for synchronous
   validation-failure `on_error` calls** — those fire on the event loop before `safe_run`
   returns, when the widget is guaranteed mounted. Adding the guard to synchronous paths is
   harmless but misleading.
3. **Callbacks execute on the event loop** — the helpers schedule them via
   `app.call_from_thread` internally. Inside a callback body, call widget methods directly;
   do NOT wrap in another `app.call_from_thread(...)` (double scheduling raises
   `RuntimeError`). The `app` reference is captured once at `safe_run` dispatch time; widget
   callers pass `self` as `caller` and the helper resolves the app.
4. `get_current_worker().is_cancelled` — helper's internal worker thread body checks this
   **inside the worker thread** at **two points**: (1) before calling `subprocess.run`, and
   (2) after `subprocess.run` returns and before dispatching any callback via `_safe_callback`.
   If cancelled at either point, return without calling `_safe_callback` — callbacks are
   silently dropped. `get_current_worker()` (from `textual.worker`) raises `NoActiveWorker`
   if called from the event loop — this check must NEVER appear inside a callback body
   executing on the event loop. `get_current_worker()` **works in `thread=True` workers**
   in Textual 8.2.3 — confirmed: `worker.py::run_callable` calls `active_worker.set(self)`
   before invoking non-async callables, so `get_current_worker()` succeeds inside the thread.
5. **Weak references** are not required for the default pattern — the `is_mounted` guard is
   sufficient. If a future widget-lifecycle bug emerges, upgrade specific call sites to use
   `weakref.ref(self)` and check `ref() is not None` in the callback.

### 6.2 App-lifecycle hook

`io_boundary.py` exposes `cancel_all(app)` which calls
`app.workers.cancel_group(app, "io_boundary")` (two args: node + group name). Wire into
`HermesApp.on_unmount` so pending workers are killed cleanly on app exit.

`cancel_all(app: App) -> None` implementation body is exactly one statement:
`app.workers.cancel_group(app, "io_boundary")`. Do NOT call `app.workers.cancel_all()` — that
cancels **all** workers on the app regardless of group, which would kill unrelated Textual
framework workers and session workers.

**Known limitation:** `on_unmount` only fires on graceful app exit. `SIGKILL` terminates the
process without calling `on_unmount` — workers are abandoned (OS reclaims resources). This is
acceptable; do NOT add `signal.signal(SIGKILL, ...)` (illegal in Python — `SIGKILL` cannot be
caught or handled).

**Verify `WorkerManager.cancel_group` signature before implementing:** check
`textual/worker_manager.py` in Textual 8.2.3. If the signature is `cancel_group(group: str)`
(one arg), change to `app.workers.cancel_group("io_boundary")`. If it is
`cancel_group(node: DOMNode, group: str)` (two args), use `app.workers.cancel_group(app, "io_boundary")`.
The two-arg form is what `reference_tui_facts.md` documents; confirm before coding.

### 6.3 Worked example (documented in module docstring)

```python
# From a Widget action handler — opening a file path:
def action_open_file(self) -> None:
    safe_open_url(
        self,                                          # caller = self (Widget)
        Path(self._path).resolve().as_uri(),           # cross-platform file:// URI
        on_error=lambda exc: (
            self._flash_header(f"open failed: {getattr(exc, 'reason', str(exc))}")
            if self.is_mounted else None
        ),
    )
```

Notes: `self` passed as `caller`; `_resolve_app` walks to `self.app` internally.
Callbacks execute **on the event loop** (scheduled via `call_from_thread` inside the helper)
— call widget methods directly, never wrap in another `call_from_thread`.
`on_error` checks `is_mounted` before touching widget state. `on_success` is omitted
(xdg-open returns immediately; no stdout to read).

---

## 7. Test plan

**Targeted file: `tests/tui/test_io_boundary.py`.** 40 tests in this file. Phase B adds ~15–25
additional tests in existing test files alongside each migrated call site.

### Validator tests (8)

- T-URL-01 accepts `https`, `http`, `file://`, `mailto:`
- T-URL-02 rejects `javascript:`, `data:`, `vbscript:`, `about:`, empty
- T-URL-03 normalizes `file://` paths containing `..` via `Path.resolve(strict=False)` (returns accepted URL with resolved path); rejects `file://` with control chars in path
- T-URL-04 strips whitespace, canonicalizes
- T-URL-05 `mailto` regex accepts common forms, rejects `mailto:not-an-email`
- T-PATH-01 rejects shell metachars, newlines, null bytes
- T-PATH-02 `sandbox_root` rejects traversal
- T-PATH-03 `expanduser` + `resolve` round-trip

### Helper dispatch tests (23)

- T-RUN-01 `safe_run` dispatches to worker, `on_success` fires via `call_from_thread`
- T-RUN-02 `on_error` fires on non-zero rc
- T-RUN-03 `on_timeout` fires on `TimeoutExpired`; `on_error` does NOT fire
- T-RUN-04 cancelled worker → no callbacks fire
- T-RUN-05 `safe_run` with empty `cmd` list → returns `None` synchronously, `on_error(ValidationError, "")` fires before `safe_run` returns (no `await pilot.pause` needed)
- T-RUN-06 `safe_run` with `on_timeout=None` → timeout fires, no callback, no exception raised; worker exits cleanly
- T-RUN-07 `safe_run` happy path with `capture=False` → `on_success("", "", 0)` fires (both stdout and stderr are empty strings, not `None`)
- T-OPEN-URL-01 rejects invalid URL → `on_error(ValidationError)`, no spawn
- T-OPEN-URL-02 valid URL → dispatches `safe_run([opener, url])`; mock `sys.platform` to `"linux"` and assert `safe_run` called with `["xdg-open", url]`
- T-OPEN-URL-03 mock `sys.platform` to `"darwin"` → argv is `["open", url]`; mock to `"win32"` → argv is `["cmd.exe", "/c", "start", "", url]` (two sub-cases, one test or two)
- T-OPEN-URL-04 `on_error=None` (default) → invalid URL silently discarded, no exception, no crash
- T-READ-01 `safe_read_file` dispatches read to worker, `on_done(content: str)` fires (default `encoding="utf-8"`)
- T-READ-02 `safe_read_file` file exceeds `max_bytes` → `on_error(FileTooLargeError)` fires via `_safe_callback`
- T-READ-03 `safe_read_file` with `encoding=None` → `on_done(content: bytes)` fires (binary mode)
- T-WRITE-01 `safe_write_file` append mode + fire-and-forget (`on_done=None`)
- T-WRITE-02 `safe_write_file` with shell-metachar path → `on_error(ValidationError)` fires synchronously before worker spawned
- T-WRITE-03 `safe_write_file` with `mkdir_parents=True` → parent directory created before write; `_validate_path` called with `mkdir_parents=True` (assert call signature)
- T-EDIT-01 `safe_edit_cmd` with `app._suspend_busy = True` → `on_error(SuspendBusyError)` fires synchronously; `app.suspend()` is not called
- T-EDIT-02 `safe_edit_cmd` with a GUI editor binary in `cmd_argv` (e.g. `["code"]`) → delegates to `safe_open_url` with `on_error=on_error`; `app.suspend()` is not called
- T-EDIT-03 `safe_edit_cmd` with empty `cmd_argv` and no `$EDITOR`/`$VISUAL` → delegates to `safe_open_url("file://...")` with `on_error=on_error`; `app.suspend()` is not called
- T-EDIT-04 `safe_edit_cmd` full happy path: terminal editor, `app._suspend_busy` False → `app.suspend()` called; `subprocess.run` called with `[*cmd_argv, str(resolved_path)]`; `on_exit()` called after `suspend()` exits; `app._suspend_busy` reset to False
- T-EDIT-05 `safe_edit_cmd` full chain: terminal editor with `line=42` → argv is `[*cmd_argv, "+42", str(resolved_path)]` (line flag precedes filename)
- T-EDIT-06 `safe_edit_cmd` with a path containing a shell metachar (e.g. `"/tmp/foo;bar"`) → `on_error(ValidationError)` fires synchronously at step 2; `app._suspend_busy` is NOT set; `app.suspend()` is NOT called

### Boundary test (7)

- T-BOUND-01a (Phase A) scans tree, returns a list (possibly empty), prints warning; test passes regardless of violation count — pure smoke test for scanner function
- T-BOUND-01b (Phase A) writes a synthetic `subprocess.run(...)` call to `tmp_path / "synthetic.py"` (pytest `tmp_path` fixture), then calls the scanner function directly with `[tmp_path / "synthetic.py"]` as the file list (bypassing the real TUI directory scan); asserts the scanner finds exactly one violation — verifies detection works independently of current migration state
- T-BOUND-02 (`test_no_sync_io`, Phase C) same scan, asserts zero violations; `skipif` marker removed in Phase C commit
- T-BOUND-03 `# allow-sync-io: reason` opts out a call; reason extraction works
- T-BOUND-04 reason with fewer than 3 chars (`# allow-sync-io: ok`) is still flagged as violation; zero-length reason (`# allow-sync-io:`) also flagged; 1-char and 2-char boundary cases both asserted
- T-BOUND-05 two-line lookback: comment on line N-1 (above the call) exempts it
- T-BOUND-06 two-line look-ahead: comment two lines BELOW the `subprocess.run(` opening line (e.g., on a `timeout=15  # allow-sync-io: reason` continuation line) exempts the call; verifies the `[lineno-2, lineno+2]` window works in both directions

### Integration tests (2)

- T-INT-01 `app.run_test()` pilot: press button wired to `safe_open_url` with a `javascript:` URL; pause; verify `on_error` fired with `ValidationError`
- T-INT-02 `app.run_test()` pilot: press button wired to `safe_open_url` with a valid `https://` URL and `on_error=mock_err`; mock `subprocess.run` to return rc=0; pause; verify `mock_err` was NOT called (no validation error, no spawn error). Note: `safe_open_url` has no `on_success` parameter — the only assertion available is absence of `on_error`.

### Test gotchas

- Patch `subprocess.run` at `hermes_cli.tui.io_boundary.subprocess.run` (module-bound name).
- Use `asyncio.get_running_loop()` not `get_event_loop()` in sync fixtures (Python 3.10+
  deprecation — `feedback_asyncio_deprecation.md`).
- For `call_from_thread` verification, patch `app.call_from_thread` and assert the exact
  call form. Use concrete values, not placeholders:
  - success: `mock_cft.assert_called_with(on_success, "graph TD\nA-->B", "", 0)`
  - error: `mock_cft.assert_called_with(on_error, exc_instance, "mmdc: command not found")`
  Replace with whatever the patched `subprocess.run` returns in the test. `assert_called_once()`
  alone is insufficient — it passes even if wrong args or wrong callback are supplied.
- Worker tests: use `await pilot.pause(delay=0.1)` to let the worker thread dispatch; don't
  poll.
- Boundary test runtime must stay under 2 s — parse each file once, cache the AST per-file
  in `functools.lru_cache`.

---

## 8. Phases

Each phase is independently shippable; each is a separate commit/PR.

### Phase A — Land the helper + warning-only test (~1 day)

- Create `hermes_cli/tui/io_boundary.py` with all helpers.
- Create `tests/tui/test_io_boundary.py` with validator + helper tests (warning-only
  boundary scan).
- Wire `cancel_all()` into `HermesApp.on_unmount`.
- No existing call sites changed. All violations printed but green.
- Docs: add a section to `tui-development/SKILL.md` describing the boundary module,
  callback pattern, and exemption comment. **One** new skill section, not a rewrite.

**Exit criteria:** new module imports; all new tests in `test_io_boundary.py` pass — this
includes T-BOUND-02, which is written in Phase A with the `skipif(not HERMES_IO_BOUNDARY_STRICT)`
marker and therefore passes (skipped) without the env var set; boundary scan prints violations
to stdout (count will be ~12–18 depending on current state; record the **stdout output from
T-BOUND-01a run manually with `pytest -s`** — file + lineno for each violation — in the
Phase A commit message for Phase B tracking; this is `pytest -s` stdout output, not a
captured fixture assertion; the count alone is insufficient because a later exemption comment
silently reduces it without removing a real violation from the list). T-BOUND-01a is a pure
smoke test that prints results but asserts nothing about violation count. T-BOUND-01b proves
detection works by injecting a synthetic `subprocess.run(...)` into a temp file in the scan
path and asserting the scanner finds it.

**Phase A → Phase B handoff:** Phase B pre-step 0 is directly driven by the T-BOUND-01a
stdout list recorded in the Phase A commit message. Before starting pre-step 0, re-run
`pytest tests/tui/test_io_boundary.py -k test_bound_01a -s` to get the current violation
list. Pre-step 0's exemption comments must cover every violation in that list that is
designated "permanent exemption" in §5. After pre-step 0 lands, re-run T-BOUND-01a — the
remaining violations should match exactly the migration steps 1–9. Phase B uses this
post-pre-step-0 list to track which violations each step resolves.

### Phase B — Migrate all call sites (~2–3 days)

Order (highest-severity first, to make each intermediate commit defensible).

**Pre-step 0 (first Phase B commit):** Add `# allow-sync-io:` comments to ALL permanent
exemptions in a single commit. Complete list (must be exhaustive so the violation list after
pre-step 0 is a faithful progress tracker for steps 1–9):
- `services/bash_service.py:68` — `# allow-sync-io: long-lived Popen in @work(thread=True, group='bash'), off event loop`
- `media_player.py:*` — `# allow-sync-io: long-lived mpv handle, managed lifecycle, already in worker`
- `headless_session.py:33,101` — `# allow-sync-io: init-time, one-shot, no event loop running`
- `workspace_tracker.py:287,297` — `# allow-sync-io: dispatched from run_worker context, not event loop`
- `session_manager.py:62` — `# allow-sync-io: flock-locked write on event loop — <0.1ms on local FS; NFS risk accepted; worker migration deferred to separate PR`
- `session_manager.py _verify_cmdline` (in `is_alive()`) — `# allow-sync-io: dead code — get_orphans() has no external callers; _verify_cmdline is unreachable; revisit if get_orphans() is wired up`
- `_app_utils.py:33` — `# allow-sync-io: module-level lag logger, <100 bytes per call, event-loop impact negligible`
  **Required pre-commit action:** verify that `_log_lag` wraps its `open(...)` call in
  try/except. If it doesn't, add `try: ... except OSError: pass` around the open+write. Do
  not let a disk-full or permission error from a lag logger propagate to the event loop.
  Add the comment only after the try/except is confirmed or added.
- `widgets/__init__.py:193` — `# allow-sync-io: skin init, one-shot at startup`
- `tool_panel.py:1248` — `# allow-sync-io: tempfile under 4KB, fallback path for pbcopy`
- `emoji_registry.py:63,154,169,296` — `# allow-sync-io: already in worker thread, PILImage.open is not event-loop-blocking`
- `kitty_graphics.py:576` — `# allow-sync-io: already in worker thread, PILImage.open is not event-loop-blocking`
- `preview_panel.py:187` — `# allow-sync-io: already in worker thread, PILImage.open is not event-loop-blocking`
- `perf.py:45` — `# allow-sync-io: perf test harness, manual invocation only`

This immediately reduces the violation list to only the genuine in-progress migrations, so
each subsequent step gives a faithful progress signal.

1. `math_renderer.py:183` (P2 — worst freeze)
2. `tool_panel.py:392,1077` (P3 — user-visible actions)
3. `widgets/status_bar.py:804` + `services/context_menu.py:~282` (P3/P6 + E2)
4. `tool_panel.py:~1012,~1015` (both branches of `action_open_primary`) → `:~1012`
   (editor branch) → `safe_edit_cmd` with suspend (UX change); `:~1015` (xdg-open branch)
   → `safe_open_url`. Both in same commit. Named test in `test_tool_panel.py`:
   T-TOOLPANEL-EDITOR-01 — mock `safe_edit_cmd`; trigger `action_open_primary` with a
   terminal editor; assert `safe_edit_cmd` called with correct `cmd_argv`, `path`, `on_exit`;
   assert `subprocess.Popen` is NOT called directly.
5. `services/context_menu.py:~298` → `safe_open_url` (already-worker case)
6. `input/widget.py:~135` middle-click paste
7. `services/theme.py:~190` clipboard fallback
8. `input/_history.py:59` → migrate to `safe_write_file` (§5 directive). (`_app_utils.py:33` exemption comment already added in pre-step 0.)
9. `desktop_notify.py` — migrate all 4 `subprocess.run` calls (lines 56,62,71,80) to
   `safe_run`. **Architectural pattern**: add `caller: App | Widget` as a parameter to the
   module's public `notify(title, body, *, caller, sound=False, sound_name="Glass")` function,
   and thread it through to each private helper: `_notify_macos(title, body, *, caller,
   sound=False, sound_name="Glass")`, `_notify_linux(title, body, *, caller, sound=False,
   sound_name="Glass")`, and `_play_linux_sound(*, caller, sound_name="Glass")`. Each helper
   replaces its `subprocess.run(...)` with `safe_run(caller, [...], timeout=..., on_error=None)`
   (fire-and-forget, no `on_success`). **DELETE the `_run()` inner function and the
   `threading.Thread(target=_run, daemon=True).start()` line in `notify()`**: after migration,
   `notify()` calls `_notify_macos` / `_notify_linux` directly on the event loop — `safe_run`
   dispatches to a worker thread internally. The daemon thread was only needed because the old
   `subprocess.run` calls were blocking; removing it eliminates a double-thread wrapper.
   **`_maybe_notify` in `app.py` (line 1640)**: update to pass `caller=self` when calling
   `notify(title, body, sound=..., sound_name=..., caller=self)` — `self` is `HermesApp`
   (inherits from `App`), satisfying the `App | Widget` constraint. The call site in
   `services/` that invokes `notify()` must also pass `caller=self.app`. Remove the §4.1
   boundary test skip for `desktop_notify.py` in the same commit — after migration it must
   pass the boundary test like all other modules.
   Named tests (add to `tests/tui/test_desktop_notify.py` — test `notify()` and helpers
   directly, not `_maybe_notify` which lives in `app.py`):
   - T-NOTIFY-01 call `notify(title, body, caller=mock_app)` on macOS (mock `sys.platform="darwin"`) → `safe_run` called with osascript argv; `caller` is `mock_app`; no daemon thread spawned
   - T-NOTIFY-02 call `notify(title, body, caller=mock_app)` on Linux → `safe_run` called with notify-send argv
   - T-NOTIFY-03 call `notify(title, body, caller=mock_app, sound=True)` on Linux → `safe_run` called with canberra-gtk-play argv; `on_error=None` (fire-and-forget)
   - T-NOTIFY-04 call `notify(title, body, caller=mock_app, sound=True)` paplay fallback path → `safe_run` called with paplay argv; `on_error=None`
   - T-NOTIFY-05 boundary test no longer skips `desktop_notify.py` (scanner finds zero violations after migration)

Each migration gets a focused unit test in the target module's existing test file
(~1–2 per site). Expected ~15–25 new test cases across existing test files.

**Exit criteria:** `HERMES_IO_BOUNDARY_STRICT=1 pytest tests/tui/test_io_boundary.py -k test_no_sync_io` passes (T-BOUND-02 reports zero unexempted violations). Existing tests for
affected widgets still pass (`test_tool_panel.py`, `test_status_widgets.py`,
`test_math_renderer.py`, `test_hermes_input.py`, `tests/tui/input/test_*.py`,
`tests/tui/services/test_*.py`, `tests/tui/test_desktop_notify.py` — run only the touched
files per `feedback_tui_test_scope.md`).

### Phase C — Flip boundary test to hard-fail (~1 hour)

- One commit: remove the `@pytest.mark.skipif(not os.environ.get("HERMES_IO_BOUNDARY_STRICT"), ...)` marker from `test_no_sync_io` (T-BOUND-02). The `assert not violations` body was written in Phase A; no other test body changes needed.
- Update `SKILL.md` note to say "boundary test fails on new violations".

**Exit criteria:** T-BOUND-02 (`test_no_sync_io`) passes with `assert len(violations) == 0` —
no `skipif` marker, no env var required. CI is strict. Any new `subprocess`/`open` in
`hermes_cli/tui/` fails the build unless accompanied by `# allow-sync-io:` with a reason.

---

## 9. Risks

### R1 — `$EDITOR` suspend + `notify.sock` + parallel sessions

Parallel-sessions spec (`reference_tui_facts.md`) notes signal/stdin quirks when background
sessions write to the foreground session's `notify.sock` during a `suspend()`. Editor
session is a full-terminal takeover; incoming notifications written to stdin could corrupt
editor state.

**Mitigation:** before `safe_edit_cmd` calls `suspend()`, temporarily unmount the
`_NotifyListener` (or set a `_suspended: bool` flag the listener checks before calling
`call_from_thread`). Restore on suspend exit. Document in Phase B commit message.

### R2 — `tte_runner` + `safe_edit_cmd` collision

`tte_runner.py` and `IOService.play_effects_async` (`services/io.py:~142`) both use
`with app.suspend()`. If two code paths try to suspend simultaneously, Textual raises
`RuntimeError: already suspended`.

**Mitigation:** Add `HermesApp._suspend_busy: bool = False` attribute (in `app.py __init__`,
after `self.hooks`). `safe_edit_cmd` checks the flag and calls `on_error(SuspendBusyError)`
if busy. `IOService.play_effects_async` does **not** currently have this guard — Phase A work
item. The existing body is:
```python
async def play_effects_async(self, ...) -> bool:
    loop = asyncio.get_running_loop()
    with self.app.suspend():
        return await loop.run_in_executor(None, _run_effect_sync, ...)
```
Insert the guard immediately after the function signature. The complete authoritative body
(do not write an intermediate version without the `except Exception` block; replace `...` in
`run_in_executor(None, _run_effect_sync, ...)` with the actual arguments forwarded from
`play_effects_async`'s own parameters — the `...` is a placeholder, not literal code):
The check+set must come before `loop = asyncio.get_running_loop()` AND before
`with self.app.suspend():` — no `await` between check and set. Inside the `with` block, use
bare `await loop.run_in_executor(...)` (no `return`) — using `return await ...` would make
the `return True` statement after the `with` block unreachable; bare `await` lets execution
fall through to `return True` after the context manager exits normally.
**Exception contract:** if `_run_effect_sync` raises (e.g. `OSError`), the exception
propagates through the `try` block; `finally` resets `_suspend_busy`; the exception escapes
to the caller. The `-> bool` annotation means callers expect only `True`/`False` — catch
`Exception` inside the `try` block and `return False` rather than letting exceptions propagate.
The complete authoritative body (replace `<params>` with the actual signature forwarded from
the existing `play_effects_async` method; replace `_run_effect_sync, <args>` with the actual
positional args forwarded to the sync runner — do NOT write `...` literally):
```python
async def play_effects_async(self, <params>) -> bool:
    if self.app._suspend_busy: return False  # check — no await before this point
    try:
        self.app._suspend_busy = True        # set as first line inside try — consistent with safe_edit_cmd
        loop = asyncio.get_running_loop()
        with self.app.suspend():
            await loop.run_in_executor(None, _run_effect_sync, <args>)
        return True
    except Exception:
        return False  # effect failed; caller sees False, not an exception
    finally:
        self.app._suspend_busy = False
```
`<params>` and `<args>` are placeholders in this spec; the implementer must substitute the
real parameter list from the existing method. `self.app._suspend_busy = True` is the first
line inside the `try` block — consistent with `safe_edit_cmd`'s pattern. Both the check
(before the try) and the set (first line inside the try) are synchronous with no `await`
between them — the atomicity guarantee holds since Textual's event loop is single-threaded.
`finally` always resets the flag.
After the Phase A guard is added, `play_effects_async` returns `bool` (`True` = effect played,
`False` = busy or failed — no `on_error` callback needed; callers handle the `False` return). Both
`safe_edit_cmd` and `play_effects_async` use the same `_suspend_busy` flag — the single
canonical flag name on `HermesApp`.

**Caller migration contract:** existing callers of `play_effects_async` that discard the return
value or check `if await play_effects_async():` must be updated: `if not await
self._svc_io.play_effects_async(...): self.app.notify("animation skipped (editor active)",
severity="warning")` — or at minimum log a debug message. Grep for `play_effects_async` callers
in `services/` and `app.py` and update all of them in the Phase A commit.

**Atomicity note**: `play_effects_async` is `async def`. The check (`if app._suspend_busy`)
occurs before the `try` block; the set (`app._suspend_busy = True`) is the first line inside
the `try`. Both are synchronous with no `await` between them. Since Textual's event loop is
single-threaded, two consecutive synchronous operations cannot be interrupted by another
coroutine — there is no race between check and set as long as no `await` appears between
them. This is the correct pattern; no lock is needed. The set is inside the `try` (matching
`safe_edit_cmd`) so that a hypothetical error during assignment doesn't leave the flag stuck
— `finally` handles the reset in all cases.

Add a test in `tests/tui/test_io_boundary.py` that patches `app._suspend_busy = True` and
asserts `on_error` receives `SuspendBusyError`. Phase A work item: add the `_suspend_busy`
guard to `IOService.play_effects_async`.

### R3 — Boundary test false positives

`ast.parse` walks may flag test files themselves (which legitimately call `subprocess.run`
when patching). Scope the scan to `hermes_cli/tui/**/*.py`, explicitly excluding
`tests/**/*.py`. Tests can test real subprocess calls in fixtures without tripping the
boundary.

### R4 — Callback-in-unmounted-widget crashes

The `is_mounted` guard is necessary but easy to forget. Consider making `safe_run`'s
callback dispatcher automatically check `isinstance(cb.__self__, Widget) and not
cb.__self__.is_mounted: return` — but this adds reflection and is brittle. **Decision: do
not auto-guard.** Document the pattern prominently; enforce via code review only.

### R5 — `call_from_thread` latency

Re-entering the event loop adds one tick (~16 ms at 60 Hz target, often 50–100 ms under
load). Middle-click paste and clipboard flash hints now appear one tick later. Acceptable —
it's still much better than the current behaviour where the entire loop freezes during
spawn.

### R6 — Test flakiness

Worker-thread tests are a classic flake source. Mitigations in the test file:
- Always `await pilot.pause(delay=0.1)` after dispatch, not a bare `pause()`.
- Patch `subprocess.run` to return deterministic values; never spawn real processes in
  tests.
- Use `pytest.mark.asyncio` consistently (already the project convention).

---

## 10. Gotchas (to codify in module docstring + SKILL.md)

- `call_from_thread` is on **App**, not Widget. Widget callers must go through `self.app`.
  (Recap of `reference_tui_facts.md`.)
- `get_current_worker().is_cancelled` — always check in the worker before long ops and
  before callback dispatch.
- **Cancelling the `Worker` does NOT kill the subprocess.** `w.cancel()` cancels the Textual
  asyncio task wrapping the worker — but the worker thread running `subprocess.run` is
  already blocked and is not interrupted. The subprocess continues until its natural exit or
  `timeout`. Callbacks are silently dropped once the cancellation flag is set (§6.1 rule 4).
  Callers that need immediate subprocess termination must not rely on `w.cancel()` — they
  need a `Popen` handle to call `.terminate()` / `.kill()`. `safe_run` does not expose this.
- `if not self.is_mounted: return` at the top of every callback body.
- Never re-import `subprocess` inside a function branch — Python scoping will treat it as
  local throughout, breaking earlier uses (skill §"Local import shadowing module-level
  alias").
- `subprocess.run(..., shell=True)` is **banned**. Helper enforces `shell=False` by never
  exposing the argument.
- `tempfile.NamedTemporaryFile` + sync write is exempt — temp files are small, local, and
  unavoidable for subprocess-input handoffs.
- Path validator uses `resolve(strict=False)`. For **non-existent** paths this is purely
  lexical (no FS touch). For **existing** paths it follows symlinks — fast on local FS
  (<0.1 ms), but on a slow/broken symlink chain can stall. The stall risk is only for
  existing symlink paths on slow FS (NFS, hung FUSE). Callers in hot paths can pre-resolve
  and pass `Path` directly (extend helper to accept `str | Path` per §2.1).
- `urlparse("file:///etc/passwd").path` is `/etc/passwd` — correct — but
  `urlparse("file:///etc/../etc/passwd").path` is `/etc/../etc/passwd` — the parser does
  NOT normalize. Path component must go through a separate `Path(...).resolve()` check.
- **Cross-OS `file://` URI construction**: always use `path.as_uri()` (from `pathlib.Path`)
  for `file://` URI generation — never `"file://" + str(path)`. On Windows, `str(Path)` uses
  backslashes and `"file://C:\\Users\\..."` is an invalid URI. `path.as_uri()` produces the
  correct `file:///C:/Users/...` form. On Linux, `path.as_uri()` is equivalent to
  `"file://" + str(path)` for absolute paths — no difference. The spec uses `path.as_uri()`
  everywhere in migration patterns (§5) for this reason.
- **`_validate_url` on Linux with Windows `file://` paths**: if someone passes
  `file:///C:/Users/foo` on Linux, `Path(parsed.path).resolve(strict=False)` on Linux
  treats `C:` as a filename component and resolves to `<cwd>/C:/Users/foo`. This is a
  cross-OS testing edge case; `_validate_url` is not expected to handle it correctly when
  running on the wrong OS. Do NOT attempt OS-detection inside `_validate_url`.

---

## 11. Non-goals

- **Not** a rewrite of `math_renderer.py` math-to-image pipeline. Only wires
  `subprocess.run` through `safe_run` so the stub is correct; the PIL/Kitty rendering
  pipeline is untouched.
- **Not** replacing the inline image or Kitty graphics paths. Both already run in workers;
  migration is cosmetic and deferred to Phase B cleanup (or later).
- **Not** touching agent-runtime async subprocess. The agent has its own
  `asyncio.create_subprocess_exec` patterns in `agent/tools/`. This spec is TUI-only. If
  the agent runtime ever imports from `hermes_cli/tui/`, the boundary test will flag it.
- **Not** building an async file API (à la `aiofiles`). All helpers use `@work(thread=True)`
  + blocking calls, which is simpler and matches the existing Textual worker pattern in
  the codebase.
- **Not** touching `tte_runner.py` — it uses Python library APIs (no `subprocess` or `open`
  calls). The scanner will find no violations in `tte_runner.py`; no exemption comment is
  needed. §9 R2 discusses the `suspend()` collision risk between TTE and `safe_edit_cmd`,
  which is a runtime concern, not a boundary scanner concern.
- **Not** changing the `os.execvp` session-switch contract. That's intentional
  event-loop-exit and stays.
- **Not** unifying with `subprocess` usage in `hermes_cli/` (non-TUI code). Out of scope;
  the boundary scan only walks `hermes_cli/tui/`.

---

## 12. Acceptance gates (summary for reviewer)

| Gate | Phase | Check |
|---|---|---|
| Helper module imports without error | A | `python3 -c "from hermes_cli.tui import io_boundary"` |
| Validator tests pass | A | `pytest tests/tui/test_io_boundary.py -k validator` |
| Boundary scan runs under 2 s | A | timing assertion in test: `t0 = time.perf_counter(); scan_sync_io(paths); assert time.perf_counter() - t0 < 2.0` — threshold may be loosened to 5 s on slow CI; document the chosen threshold in the test with a comment |
| All existing touched widget tests still green after migration | B | targeted `pytest` runs per `feedback_tui_test_scope.md` |
| `workspace_tracker.py` call-site context verified (off event loop) | B pre-step 0 | grep `_GitRunner\|check_output` in `workspace_tracker.py` + confirm caller is a `run_worker` context; `session_manager.py:62` is a separate exemption (flock-locked write, already documented); `_verify_cmdline` is dead code (unreachable via `get_orphans()`), exemption comment added as documentation |
| Zero unexempted violations | C | boundary test hard-fail, green CI |
| SKILL.md updated once | A | diff shows new section, no rewrites |

---

## 13. Open questions

1. ~~Should `safe_run` expose a sync variant for callers inside a worker?~~ **Resolved:** the
   `math_renderer` case (the original motivation) is handled by the `_build_mermaid_cmd` split
   (§5) — the widget dispatches via `safe_run`, not from inside a worker. The `workspace_tracker`
   and `_verify_cmdline` cases are exempted with `# allow-sync-io:`. No `safe_run_sync` needed.
   If a future pattern genuinely needs it, file a separate RFC.
2. Is the 4 KB file-size threshold for "use `safe_read_file` vs sync" correct, or should it
   be a policy call per-site? **Resolved:** the threshold is an advisory for human decision-
   making only (§1 "Rule of thumb"); the boundary test enforces the rule **absolutely** — it
   flags all `open(...)` calls regardless of file size, since file size is not statically
   inspectable. The threshold informs which exemption reason to write: sites under 4 KB
   with known-bounded content use `# allow-sync-io: <4KB, init-time>`. The 4 KB threshold
   is not enforced programmatically.
3. Should `safe_open_url` flash a default hint on every dispatch? Proposed: no — leave it
   to callers; default TUI is meant to be quiet (R8 in parent proposal).
4. `call_from_thread` latency budget — should helpers debounce/coalesce rapid clicks? Out
   of scope here; relevant only if middle-click paste becomes a throughput bottleneck.

---

*End of spec. 100% design, no code.*
