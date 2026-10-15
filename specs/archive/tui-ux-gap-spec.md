# Spec: TUI UX Gap Closure

**Status:** Draft — 2026-04-11  
**Author:** Principal Systems Architect  
**Working directory:** `/home/xush/.hermes/hermes-agent`  
**Textual version:** `>=1.0,<9` (stable: 8.2.3)  
**Context:** Addresses ten friction points identified in the April 2026 UX/UI gap analysis against Ink-based AI agent TUIs. Ordered by priority: P0 (blocking polish), P1 (perception-of-speed), P2 (cosmetic/nice-to-have).

---

## 1. Executive Summary

The audit produced ten actionable issues across three priority tiers. All ten are addressed in this spec. P0 items block "zero-friction" perception; P1 items block "elite" feel; P2 items are polish multipliers with low effort-to-impact ratios.

No new external dependencies are introduced. All implementation is either TCSS, `hermes_cli/tui/*.py` mutations, or additions to existing widget methods. Each section is self-contained and independently mergeable.

---

## 2. Issues and Implementations

---

### §2.1 — P0-A: `ctrl+r` Reverse History Search UX Fix

**Problem.** `ctrl+r` already opens `HistorySearchOverlay` (bound in `app.py::on_key` alongside `ctrl+f`). The UX gap is narrower than initially diagnosed: (a) the overlay's input placeholder is generic and gives no navigation hint to users who open it via `ctrl+r`, (b) there is no guard preventing `ctrl+r` from opening the history overlay when the completion overlay is already visible — the two overlays would stack, confusing the user, and (c) neither keybinding appears in the app's `BINDINGS` table, so they are invisible to the footer/help renderer.

**Solution.** Three targeted fixes with no new widgets:
1. Update placeholder text.
2. Add suppression guard for completion-overlay-active state.
3. Expose the bindings in `BINDINGS`.

**Implementation.**

1. **Register in `BINDINGS`** on `HermesApp` (alongside any existing entries):
   ```python
   Binding("ctrl+f", "open_history_search", "History search", show=False),
   Binding("ctrl+r", "open_history_search", "Reverse history search", show=False),
   ```
   Refactor the inline `on_key` dispatch for these two keys to call `self.action_open_history_search()`. The action method encapsulates the existing toggle logic.

2. **Add completion-overlay guard** at the top of `action_open_history_search`. The method must include the full toggle logic (open if hidden, dismiss if already visible) — copy it from the existing `on_key` handler as-is, then delete those branches from `on_key`:
   ```python
   def action_open_history_search(self) -> None:
       from hermes_cli.tui.completion_overlay import CompletionOverlay as _CO
       try:
           if self.query_one(_CO).has_class("--visible"):
               return  # don't stack overlays — completion takes priority
       except NoMatches:
           pass
       # Full toggle logic from existing on_key handler (open if hidden, dismiss if visible):
       try:
           overlay = self.query_one(HistorySearchOverlay)
           if overlay.display:
               overlay.display = False
               try:
                   self.query_one("#input-area").focus()
               except NoMatches:
                   pass
           else:
               overlay.display = True
               overlay.focus_search()
       except NoMatches:
           pass
   ```
   After extracting this logic, remove the corresponding `ctrl+f`/`ctrl+r` branches from `on_key` to avoid duplicate handling.

3. **Update `HistorySearchOverlay` input placeholder** to `"Search history  ↑↓ navigate · Enter jump · Esc close"`.

**Test plan.**
- `ctrl+r` opens `HistorySearchOverlay`.
- `ctrl+f` opens `HistorySearchOverlay` (no regression).
- `ctrl+r` with completion overlay visible: history overlay does NOT open.
- `ctrl+f` with completion overlay visible: history overlay does NOT open.
- Placeholder text reads the updated string.

**Acceptance criteria.**
- Both `ctrl+r` and `ctrl+f` open `HistorySearchOverlay`.
- Neither key opens the overlay when the completion overlay is visible.
- Placeholder text reads `"Search history  ↑↓ navigate · Enter jump · Esc close"`.
- Both bindings appear in `HermesApp.BINDINGS`.

---

### §2.2 — P0-B: OSC 8 Hyperlinks for File Paths in Agent Output

**Problem.** When the agent outputs a file path (e.g. `src/foo.py:42`), it is inert text. In Wezterm, Kitty, iTerm2, foot, and GNOME Terminal ≥ 3.26, an OSC 8 hyperlink makes the path Cmd/Ctrl+clickable to open in `$EDITOR`.

**Solution.** A new `osc8.py` module with a `inject_osc8(text)` function that post-processes strings before they are written to `CopyableRichLog`. Capability detection is lazy (no module-level cache) so `HERMES_OSC8=0` disables without restart. Only paths that resolve to existing files on disk are wrapped.

**Design constraints.**
- `_plain_lines` in `CopyableRichLog` must never contain OSC 8 sequences — copy content stays clean.
- Terminal detection uses an allowlist: only terminals known to render OSC 8 correctly get the feature. Unknown terminals get plain text.
- Opt-out via `HERMES_OSC8=0` env var or `terminal.osc8: false` config key. Effective immediately (lazy check).
- Extensionless files (`Makefile`, `Dockerfile`, `LICENSE`) are out of scope; the regex matches paths with file extensions or absolute paths starting with `/`. This is a documented limitation, not a bug.

**Implementation.**

1. **New module `hermes_cli/tui/osc8.py`:**

   ```python
   """OSC 8 hyperlink injection for file paths in agent output.

   Wraps file-path tokens in OSC 8 sequences so capable terminals make
   them clickable.  Feature detection is lazy (no module-level cache)
   so HERMES_OSC8=0 disables at runtime without restart.

   Known limitation: extensionless filenames (Makefile, Dockerfile) are
   not matched.  Only paths with extensions or starting with / are wrapped.
   """
   from __future__ import annotations
   import os
   import re
   from pathlib import Path

   # Regex: absolute path (/…) or relative path (word chars + extension).
   # Optional :line or :line:col suffix included in display text.
   # Negative lookbehind/lookahead prevents mid-word matches.
   # Named _OSC8_PATH_RE (not _PATH_RE) to avoid name collision with the
   # identically named constant in completion_context.py when both modules
   # are imported.
   _OSC8_PATH_RE = re.compile(
       r'(?<![`\w/])'
       r'((?:/[\w./\-]+|[\w./\-]+\.[\w]{1,10})'
       r'(?::\d+(?::\d+)?)?)'
       r'(?![`\w/])'
   )

   def _osc8_supported() -> bool:
       """Lazily evaluate OSC 8 terminal support.

       Called on every inject_osc8 invocation.  Cheap: env reads are
       O(1).  Module-level caching is intentionally avoided so the
       HERMES_OSC8 env var takes effect without restart.
       """
       osc8_env = os.environ.get("HERMES_OSC8", "")
       if osc8_env == "0":
           return False
       if osc8_env == "1":
           return True
       try:
           from hermes_cli.config import read_raw_config
           if not read_raw_config().get("terminal", {}).get("osc8", True):
               return False
       except Exception:
           pass
       term = os.environ.get("TERM", "").lower()
       if term in ("dumb", "linux"):
           return False
       # Kitty: sets $TERM=xterm-kitty or $KITTY_WINDOW_ID
       if "kitty" in term or os.environ.get("KITTY_WINDOW_ID"):
           return True
       term_prog = os.environ.get("TERM_PROGRAM", "").lower()
       _ALLOWLIST = frozenset({"wezterm", "iterm.app", "iterm2", "foot"})
       if any(t in term_prog for t in _ALLOWLIST):
           return True
       # VTE ≥ 0.50.0 (GNOME Terminal ≥ 3.26) exposes $VTE_VERSION as an integer string
       vte = os.environ.get("VTE_VERSION", "")
       if vte and vte.isdigit() and int(vte) >= 5000:
           return True
       return False

   def _wrap_path(path_with_loc: str, cwd: Path) -> str:
       """Return the OSC 8 escape sequence string for one path match."""
       base = path_with_loc.split(":")[0]
       p = Path(base)
       if not p.is_absolute():
           p = cwd / p
       uri = p.as_uri()  # file:///abs/path
       return f"\x1b]8;;{uri}\x1b\\{path_with_loc}\x1b]8;;\x1b\\"

   def inject_osc8(text: str, cwd: Path | None = None, _enabled: bool | None = None) -> str:
       """Wrap file-path tokens in OSC 8 hyperlink sequences.

       Returns *text* unchanged when OSC 8 is unsupported or no qualifying
       paths are found.  Only wraps tokens whose base path resolves to an
       existing file (Path.exists() check prevents false positives on
       random dotted tokens like version strings).

       *_enabled* is an internal fast-path parameter.  When callers have
       already evaluated ``_osc8_supported()`` (e.g. ``write_with_source``),
       they pass the result here to avoid a second env/config read.
       """
       enabled = _enabled if _enabled is not None else _osc8_supported()
       if not enabled or not text:
           return text
       if cwd is None:
           cwd = Path.cwd()

       def _replace(m: re.Match) -> str:
           token = m.group(1)
           base = token.split(":")[0]
           p = Path(base) if Path(base).is_absolute() else cwd / base
           if p.exists():
               return _wrap_path(token, cwd)
           return token

       return _OSC8_PATH_RE.sub(_replace, text)
   ```

2. **Wire into `CopyableRichLog.write_with_source`** in `hermes_cli/tui/widgets.py`:

   The key constraint is that `_plain_lines` must stay clean (no OSC 8 sequences), while the displayed text gets OSC 8 wrapping. The ANSI string from the caller already has color/bold — OSC 8 sequences are transparent to Rich's `Text.from_ansi()` parser and do not strip colors.

   ```python
   from hermes_cli.tui.osc8 import inject_osc8

   def write_with_source(self, styled: Text, plain: str, **kwargs: Any) -> "CopyableRichLog":
       """Write styled text to display; store plain text for clipboard."""
       self._plain_lines.append(plain)  # plain: no ANSI, no OSC 8 — clean
       # Rebuild display string from plain text, applying OSC 8 to path tokens.
       # Text.from_ansi() is re-run on the (potentially OSC-8-enriched) string.
       # Color information is in `plain` only as ANSI escapes; since `plain` is
       # already stripped by _strip_ansi(), we use `styled`'s ansi string instead.
       # To preserve colors: convert styled Text → ANSI string, inject OSC 8, re-parse.
       try:
           from rich.console import Console as _Console
           import io as _io
           buf = _io.StringIO()
           con = _Console(file=buf, force_terminal=True, width=10000, highlight=False)
           con.print(styled, end="")
           ansi_str = buf.getvalue()
       except Exception:
           ansi_str = plain
       display_str = inject_osc8(ansi_str)
       return self.write(Text.from_ansi(display_str), **kwargs)
   ```

   **Note on the rich→ANSI roundtrip:** The above approach (Console.print → StringIO → re-parse) is heavy. A lighter alternative is to check whether `OSC8_ENABLED` (the lazy check) would return False for the current environment before doing any work: `if not _osc8_supported(): return self.write(styled, **kwargs)`. This makes the fast path (OSC 8 disabled, which is most users) zero-overhead.

   Simplified form with fast path. The `_osc8_supported()` check is called once here;
   `inject_osc8` is called only when the fast-path check passes, so there is no
   double-evaluation of the env/config on the slow path:
   ```python
   from hermes_cli.tui.osc8 import inject_osc8, _osc8_supported

   def write_with_source(self, styled: Text, plain: str, **kwargs: Any) -> "CopyableRichLog":
       self._plain_lines.append(plain)
       if not _osc8_supported():
           return self.write(styled, **kwargs)
       # OSC 8 path: reconstruct ANSI string from styled Text, inject links, re-parse.
       # inject_osc8 is NOT called with the _osc8_supported guard here — we already
       # checked it above.  Pass the ANSI string directly; inject_osc8 will call
       # _osc8_supported() again internally, but since we're on the enabled path,
       # the redundant call is a cheap env read and functionally correct.
       try:
           import io as _io
           from rich.console import Console as _Console
           buf = _io.StringIO()
           _Console(file=buf, force_terminal=True, width=10000, highlight=False).print(styled, end="")
           ansi_str = buf.getvalue().rstrip("\n")  # strip trailing newline added by Console.print
           # Pass _enabled=True: we already called _osc8_supported() above,
           # so inject_osc8 skips the redundant env/config read.
           return self.write(Text.from_ansi(inject_osc8(ansi_str, _enabled=True)))
       except Exception:
           return self.write(styled, **kwargs)  # fallback: no OSC 8
   ```
   The `.rstrip("\n")` removes the trailing newline `Console.print()` always appends, which would otherwise add a blank line after every output line.

3. **`osc52_probe.py` doc comment:** Add a one-line reference:
   ```python
   # See also: hermes_cli/tui/osc8.py for OSC 8 hyperlink capability detection.
   ```

**Test plan.**
- `inject_osc8("/home/user/foo.py:42", cwd)` when `/home/user/foo.py` exists → output contains `\x1b]8;;file:///home/user/foo.py\x1b\\`.
- `inject_osc8("src/app.py", cwd)` when `(cwd/"src/app.py").exists()` → wrapped.
- `inject_osc8("src/nonexistent.py", cwd)` → unchanged.
- `monkeypatch.setenv("HERMES_OSC8", "0")` then call `inject_osc8` → returns text unchanged (lazy check reads env on each call).
- `monkeypatch.setenv("HERMES_OSC8", "1")` → forces enabled regardless of terminal type.
- `_osc8_supported()` with `TERM=dumb` → `False`.
- `_osc8_supported()` with `KITTY_WINDOW_ID=1` → `True`.
- `_osc8_supported()` with `VTE_VERSION=5001` → `True`.
- `_osc8_supported()` with `VTE_VERSION=abc` (non-numeric) → no exception; returns `False`.
- `write_with_source` with OSC 8 active: `_plain_lines` entry contains no `\x1b]8` sequences.

**Acceptance criteria.**
- File paths in agent output are OSC 8-wrapped in capable terminals.
- `_plain_lines` (copy source) never contains OSC 8 sequences.
- `HERMES_OSC8=0` disables the feature without restart (lazy check).
- `HERMES_OSC8=1` forces enable for testing without a capable terminal.
- Non-numeric `VTE_VERSION` does not raise.
- Kitty detected via `KITTY_WINDOW_ID` or `xterm-kitty` in `$TERM`.

---

### §2.3 — P0-C: Path Completion Debounce

**Problem.** `_show_path_completions` calls `provider.search(fragment, Path.cwd())` on every keystroke. In a large repository (50k+ files), each keypress fires a new `@work(exclusive=True)` OS `scandir` walk. The `exclusive=True` flag cancels in-flight workers but a new walk starts immediately. Typing `@src/comp` fires 9 consecutive walks with 8 cancellations — wasteful and perceptible as a ~100ms delay before results stabilise.

**Solution.** A 120ms debounce gate in `HermesInput._show_path_completions`. Slash-command completion is exempt (it's an in-memory list, instant).

**Implementation.**

1. Add timer ref to `HermesInput.__init__`:
   ```python
   from textual.timer import Timer
   
   def __init__(self, ...):
       ...
       self._path_debounce_timer: Timer | None = None
   ```

2. Modify `_show_path_completions`:
   ```python
   def _show_path_completions(self, fragment: str) -> None:
       if self._path_debounce_timer is not None:
           self._path_debounce_timer.stop()
           self._path_debounce_timer = None
       # Show overlay immediately with empty list — no blank-flash delay
       self._set_overlay_mode(slash_only=False)
       self._push_to_list([])
       self._show_completion_overlay()
       # Debounce: fire the actual walk after 120ms of no further keystrokes
       self._path_debounce_timer = self.set_timer(
           0.12, lambda: self._fire_path_search(fragment)
       )

   def _fire_path_search(self, fragment: str) -> None:
       self._path_debounce_timer = None
       # Guard: context may have changed during the debounce window
       if self._current_trigger.context is not CompletionContext.PATH_REF:
           return
       if self._current_trigger.fragment != fragment:
           return
       try:
           provider = self.screen.query_one(PathSearchProvider)
       except NoMatches:
           return
       provider.search(fragment, Path.cwd())
   ```

3. Cancel the timer on overlay hide and on widget unmount:
   ```python
   def _hide_completion_overlay(self) -> None:
       if self._path_debounce_timer is not None:
           self._path_debounce_timer.stop()
           self._path_debounce_timer = None
       # ... existing hide logic

   def on_unmount(self) -> None:
       if self._path_debounce_timer is not None:
           self._path_debounce_timer.stop()
           self._path_debounce_timer = None
   ```

**Test plan.**
- Type `@src/c` at 50ms intervals: only one `provider.search()` call fires (after 120ms idle).
- Type then pause for > 120ms: search fires within one timer tick after silence.
- Slash-command completion is unaffected (uses `_show_slash_completions`, separate path).
- Overlay appears immediately (empty list) on first `@` press — no blank flash.
- `_hide_completion_overlay` cancels any pending timer (verify timer is `None` after).
- Widget unmount with pending timer: no exception, no dangling callback.

**Acceptance criteria.**
- `provider.search()` is called at most once per 120ms typing burst.
- No regression in slash-command completion latency.
- Timer is properly cancelled on widget unmount.

---

### §2.4 — P1-A: Phase-Aware `#input-chevron` Color State Machine

**Problem.** The `#input-chevron` (`❯`) has two visual states: cream `#FFF8DC` (idle) and `$text-muted 40%` (busy, via `--busy` class). Every tool phase — file I/O, LLM streaming, shell execution — looks identical.

**Solution.** Six chevron states driven by `spinner_label` and `agent_running`. The existing `transition: color 0.2s in_out_cubic` already declared on `#input-chevron` provides smooth interpolation at no additional cost.

The existing `--busy` class is **retired** — `_set_chevron_phase` takes over all chevron styling, and the `set_class(value, "--busy")` call in `watch_agent_running` is removed.

**Phase map:**

| Phase | Trigger | Color | CSS class |
|---|---|---|---|
| Idle | `agent_running == False`, no active phase | `#FFF8DC` (cream) | (no class) |
| File I/O | `spinner_label` tool in `_FILE_TOOLS` | `#FFBF00` (amber) | `--phase-file` |
| Shell | `spinner_label` tool in `_SHELL_TOOLS` | `#A8D46E` (sage green) | `--phase-shell` |
| Stream | `agent_running` with no recognized tool | `#6EA8D4` (sky blue) | `--phase-stream` |
| Done flash | Agent transitions `running→idle` | `#4CAF50` (green) | `--phase-done` |
| Error flash | Error surfaces from agent | `#E06C75` (red) | `--phase-error` |

**Phase priority rules (to prevent race conditions):**
- `--phase-error` is the highest priority flash. `watch_agent_running(False)` checks `chevron.has_class("--phase-error")` and skips setting `--phase-done` if error phase is already active.
- Error flash timer (1.0s) clears the class. Done flash timer (0.4s) clears the class. They cannot both be active.

**Implementation.**

1. **Add `_SHELL_TOOLS` to `app.py`** alongside `_FILE_TOOLS`:
   ```python
   _SHELL_TOOLS: frozenset[str] = frozenset({
       "bash", "run_command", "execute_command", "shell", "run_bash",
   })
   ```

2. **TCSS additions** (all transitions handled by existing `transition: color 0.2s in_out_cubic`):
   ```css
   #input-chevron.--phase-file   { color: #FFBF00; }
   #input-chevron.--phase-stream { color: #6EA8D4; }
   #input-chevron.--phase-shell  { color: #A8D46E; }
   #input-chevron.--phase-done   { color: #4CAF50; }
   #input-chevron.--phase-error  { color: #E06C75; }
   ```
   **Remove the `--busy` rule** (it is superseded):
   ```css
   /* REMOVED: #input-chevron.--busy { color: $text-muted 40%; } */
   ```

3. **New `_set_chevron_phase` method in `HermesApp`:**
   ```python
   _CHEVRON_PHASE_CLASSES = frozenset({
       "--phase-file", "--phase-stream", "--phase-shell",
       "--phase-done", "--phase-error",
   })

   def _set_chevron_phase(self, phase: str) -> None:
       """Set exactly one phase class on #input-chevron, clearing all others."""
       try:
           chevron = self.query_one("#input-chevron", Static)
           for cls in self._CHEVRON_PHASE_CLASSES:
               chevron.remove_class(cls)
           if phase:
               chevron.add_class(phase)
       except NoMatches:
           pass
   ```
   Note: `--busy` is no longer in this set; the dim-on-busy effect is replaced by phase coloring.

4. **Update `watch_spinner_label`:**
   ```python
   def watch_spinner_label(self, value: str) -> None:
       self._tool_start_time = _time.monotonic() if value else 0.0
       if value:
           tool_name = value.split("(")[0].split(" · ")[0].strip()
           if tool_name in _FILE_TOOLS:
               m = _PATH_EXTRACT_RE.search(value)
               self.status_active_file = m.group(1) if m else ""
               self._set_chevron_phase("--phase-file")
           elif tool_name in _SHELL_TOOLS:
               self.status_active_file = ""
               self._set_chevron_phase("--phase-shell")
           else:
               self.status_active_file = ""
               self._set_chevron_phase("--phase-stream")
       else:
           self.status_active_file = ""
           # spinner_label cleared mid-run (between tool calls, agent still running).
           # Revert to --phase-stream so the chevron doesn't stay amber/green
           # from the previous tool while the LLM decides its next action.
           if self.agent_running:
               self._set_chevron_phase("--phase-stream")
           # else: phase fully cleared by watch_agent_running(False) done-flash sequence
   ```

5. **Update `watch_agent_running`:**
   - Remove the existing `set_class(value, "--busy")` line entirely.
   - Add phase management:
   ```python
   def watch_agent_running(self, value: bool) -> None:
       # ... existing overlay safety guard logic ...
       if value:
           self._set_chevron_phase("--phase-stream")  # default until label arrives
       else:
           # Skip done-flash if error flash is already active (higher priority)
           try:
               chevron = self.query_one("#input-chevron", Static)
               if not chevron.has_class("--phase-error"):
                   self._set_chevron_phase("--phase-done")
                   self.set_timer(0.4, lambda: self._set_chevron_phase(""))
               # else: error timer (1.0s) will clear the phase
           except NoMatches:
               pass
       # ... rest of existing logic (disable/enable input, etc.) ...
       # REMOVE: self.query_one("#input-chevron", Static).set_class(value, "--busy")
   ```

6. **Wire error phase** — In the agent exception surface path in `cli.py`, before setting `agent_running = False`:
   ```python
   if hasattr(app, "_set_chevron_phase"):
       app.call_from_thread(app._set_chevron_phase, "--phase-error")
       # watch_agent_running(False) will see --phase-error and skip --phase-done.
       # The clear lambda runs ON the event loop (timer fires on event loop), so
       # call _set_chevron_phase directly — NOT via call_from_thread.
       app.call_from_thread(app.set_timer, 1.0,
           lambda: app._set_chevron_phase(""))
   ```
   The outer `call_from_thread` schedules `set_timer` onto the event loop from the agent thread — correct. The timer's callback lambda (`lambda: app._set_chevron_phase("")`) fires directly on the event loop and calls `_set_chevron_phase` as a plain function call — also correct. Do NOT wrap the lambda body in `call_from_thread`; `call_from_thread` is only for cross-thread scheduling and would route a redundant OS pipe wakeup from within the event loop thread.

**Test plan.**
- `watch_spinner_label("read_file(foo.py)")` → chevron has `--phase-file` only; no `--busy` or other phase class.
- `watch_spinner_label("bash(ls)")` → chevron has `--phase-shell` only.
- `watch_spinner_label("search_web(query)")` → chevron has `--phase-stream` (not in either tool set).
- `watch_agent_running(True)` with empty spinner_label → `--phase-stream` applied; no `--busy`.
- `watch_agent_running(False)` normally → `--phase-done` applied, cleared after 0.4s.
- `watch_agent_running(False)` when `--phase-error` is active → `--phase-done` is NOT applied.
- `_set_chevron_phase("--phase-file")` then `_set_chevron_phase("--phase-shell")` → only `--phase-shell` present.
- `--busy` class is never added to the chevron in any code path.

**Acceptance criteria.**
- Chevron color changes semantically based on active tool type.
- `--busy` is completely replaced by the phase system; no `--busy` class is ever added.
- No more than one phase class active simultaneously.
- Error phase is not overwritten by done phase (higher priority respected).

---

### §2.5 — P1-B: Compaction Progress Bar in `#input-rule`

**Problem.** `status_compaction_progress` (0.0–1.0) is tracked reactively but never surfaced visually. As the context window fills, the user has no progressive warning.

**Solution.** Extend `TitledRule` to accept a `progress: float` reactive. When `progress >= 0.5`, `render()` displays a two-segment bar using hardcoded hex colors (CSS variables are not resolvable inside `render()`; use `_skin_color()` for theme-awareness). Below 0.5, the rule renders unchanged.

**Implementation.**

1. **Extend `TitledRule` in `hermes_cli/tui/widgets.py`:**

   First, **rename the existing `TitledRule.render()` method to `_render_normal(self)`** — do not change its body. Then replace `render()` with the new dispatcher:

   ```python
   class TitledRule(Widget):
       progress: reactive[float] = reactive(0.0, repaint=True)

       # The existing render() body is renamed to _render_normal(); its content
       # is unchanged.  It is called by the new render() when progress < 0.5.
       def _render_normal(self) -> RenderResult:
           ...  # existing body — no changes

       def render(self) -> RenderResult:
           if self.progress < 0.5:
               return self._render_normal()
           return self._render_progress_bar()

       def _render_progress_bar(self) -> RenderResult:
           width = max(1, self.size.width)
           filled = int(width * self.progress)
           # Color ramps: 0.5–0.75 → warning amber, 0.75–0.9 → orange, ≥0.9 → error red
           # Use _skin_color for theme-awareness; fall back to hardcoded hex.
           if self.progress >= 0.9:
               bar_color = _skin_color("error_color", "#E06C75")
           elif self.progress >= 0.75:
               bar_color = _skin_color("warning_color", "#FFA726")
           else:
               bar_color = _skin_color("caution_color", "#FFBF00")
           empty_color = _skin_color("rule_dim_color", "#333333")
           t = Text()
           t.append("━" * filled, style=bar_color)
           t.append("─" * (width - filled), style=empty_color)
           return t
   ```

   **Note:** CSS transitions on `#input-rule` color are NOT used here — the color changes live inside `render()` via Rich Text spans, not CSS properties. Color changes happen instantly when `progress` crosses a threshold and triggers a repaint. This is intentional: discrete threshold-crossing (0.5, 0.75, 0.9) is more informative than a smooth gradient.

2. **Initialize `_compaction_warned` in `HermesApp.__init__`:**
   ```python
   self._compaction_warned: bool = False
   ```
   Reset when `status_compaction_progress` drops to 0.0 (compaction completed):
   ```python
   def watch_status_compaction_progress(self, value: float) -> None:
       if value == 0.0:
           self._compaction_warned = False
       try:
           self.query_one("#input-rule", TitledRule).progress = value
       except NoMatches:
           pass
       if value >= 0.9 and not self._compaction_warned:
           self._compaction_warned = True
           self._flash_hint("⚠  Context window 90% full — compaction imminent", 3.0)
   ```

**Test plan.**
- `TitledRule.progress = 0.3` → `render()` returns normal rule output (no bar).
- `TitledRule.progress = 0.7` → bar rendered; `filled = int(width * 0.7)` amber chars.
- `TitledRule.progress = 0.8` → bar rendered; color is orange (`#FFA726`).
- `TitledRule.progress = 0.95` → bar rendered; color is red (`#E06C75`).
- `TitledRule.progress = 0.0` after 0.95 → normal rule resumes.
- `watch_status_compaction_progress(0.91)` fires hint flash exactly once.
- `watch_status_compaction_progress(0.0)` resets `_compaction_warned`; re-crossing 0.9 triggers flash again.

**Acceptance criteria.**
- `TitledRule` renders a proportional fill bar when `progress ≥ 0.5`.
- Three color thresholds: amber (≥0.5), orange (≥0.75), red (≥0.9).
- Below 0.5, rule is visually unchanged.
- `_compaction_warned` is initialized in `__init__` and resets on progress=0.
- 90% threshold fires a single hint flash; resets after compaction.

---

### §2.6 — P1-C: Overlay Focus Visual Fix

**Problem.** When `ClarifyWidget` or `ApprovalWidget` appears, `#input-area` is `disabled=True` but focus remains on it. The user types `y`/`n` without any visible cursor or focus ring — functionally correct (keys bubble to app-level `on_key`) but *looks* broken.

**Solution.** Make both overlay widgets focusable and move Textual focus to them when they become active. Use `outline:` (non-layout border) for the focus ring rather than `border:` to avoid overwriting their semantic `$warning`/`$error` border colors. Focus returns to input on overlay dismiss.

**Implementation.**

1. **Make overlays focusable** — preserving existing base classes:
   ```python
   class ClarifyWidget(CountdownMixin, Widget, can_focus=True):
       ...
   class ApprovalWidget(CountdownMixin, Widget, can_focus=True):
       ...
   ```
   `can_focus=True` is a keyword argument to `Widget.__init_subclass__` and appends cleanly after existing bases.

2. **Focus the overlay when activated and restore focus on dismiss** — unified `watch_clarify_state` (both the show and dismiss branches in a single method definition):
   ```python
   def watch_clarify_state(self, value: ChoiceOverlayState | None) -> None:
       try:
           w = self.query_one(ClarifyWidget)
           w.display = value is not None
           if value is not None:
               w.update(value)
               self._hide_completion_overlay_if_present()
               self.call_after_refresh(w.focus)  # move focus to overlay
           else:
               # Restore focus to input only when agent is not running.
               # (watch_agent_running(False) handles focus restore when agent stops.)
               if not self.agent_running and not self.command_running:
                   try:
                       self.call_after_refresh(self.query_one("#input-area").focus)
                   except NoMatches:
                       pass
       except NoMatches:
           pass
   ```
   Apply the **identical pattern** for `watch_approval_state`, substituting `ApprovalWidget` and `approval_state`. Present both as single unified methods — do not split show/dismiss across two separate method definitions.

   **During agent-running + no-overlay window:** Focus is left on the overlay until `watch_agent_running(False)` fires. `watch_agent_running` already calls `call_after_refresh(widget.focus)` to restore input focus — this covers the case.

3. **TCSS focus indicator** using `outline:` to avoid clobbering semantic `border:`:
   ```css
   ClarifyWidget:focus,
   ApprovalWidget:focus {
       outline: tall $accent 50%;
   }
   ```
   `outline:` in Textual renders an additional decoration layer without affecting the widget's layout box or overriding its `border:` property.

4. App-level `on_key` handlers for `y`/`n`/digits remain unchanged — they operate at the app level regardless of which widget holds focus.

**Test plan.**
- `approval_state` set → `ApprovalWidget` has Textual focus; `outline` visible.
- `approval_state` cleared with agent not running → focus returns to `#input-area`.
- `y` and `n` keypresses processed correctly while `ApprovalWidget` is focused.
- `ClarifyWidget` with numeric choices: focus ring via `outline:`, semantic `border:` unchanged.
- `ctrl+c` during overlay active still interrupts (app-level key handler, unaffected).
- `CountdownMixin` countdown timer still works after `can_focus=True` addition.
- `approval_state` cleared while `agent_running=True` → focus NOT restored to input (guard respected).

**Acceptance criteria.**
- Focus ring (`outline:`) visible on active overlay widget.
- Semantic `border:` (`$warning`/`$error`) unchanged by focus.
- Key processing (`y`/`n`/digits) unaffected.
- Focus returns to input on overlay dismiss (when agent not running).
- `CountdownMixin` behavior unaffected.

---

### §2.7 — P2-A: "Did You Mean?" Hint on Failed Slash Commands

**Problem.** When `_show_slash_completions` finds no matches, it flashes `"Unknown command: /fragment"` with no suggestion. The `fuzzy_rank` function is already imported.

**Solution.** On no-match with a fragment ≥ 2 chars, try a single-result fuzzy rank over all commands. If a suggestion is found, substitute a "Did you mean?" hint.

**Implementation.**

1. In `HermesInput._show_slash_completions`, after `ranked = fuzzy_rank(...)` returns empty:
   ```python
   if not ranked:
       if fragment and len(fragment) >= 2:
           suggestions = fuzzy_rank(fragment, [
               SlashCandidate(display=c, command=c)
               for c in self._slash_commands
           ], limit=1)
           if suggestions:
               hint = f"Did you mean: {suggestions[0].command}?"
               duration = 2.0
           else:
               hint = f"Unknown command: /{fragment}"
               duration = 1.5
       else:
           hint = f"Unknown command: /{fragment}"
           duration = 1.5
       try:
           self.app._flash_hint(hint, duration)
       except Exception:
           pass
       self._hide_completion_overlay()
       return
   ```

**Test plan.**
- Type `/cler` (valid subsequence of `clear`: c→l→e→r all in-order): flash shows `"Did you mean: /clear?"`.
- Type `/zzzz` (no close match): flash shows `"Unknown command: /zzzz"`.
- Type `/x` (single char, no match): flash shows `"Unknown command: /x"` (< 2 char guard, no suggestion attempt).
- "Did you mean" hint has 2.0s duration; "Unknown command" has 1.5s duration.

**Note on `fuzzy_rank` and subsequence matching:** `fuzzy_rank` uses ordered-subsequence scoring. For "Did you mean?" to fire, the mistyped fragment must be a valid subsequence of the correct command. `/cler` → `/clear` works (c,l,e,r all appear in order in "clear"). `/claer` does NOT work (after c,l: `a` at position 4, but `e` appears at position 3 — not after 4), so that example is intentionally omitted.

**Acceptance criteria.**
- Close typos (valid subsequence) surface a "Did you mean?" suggestion.
- No suggestion for completely unrecognized fragments.
- Single-char fragments never attempt suggestion.
- No regression to existing "Unknown command" behavior.

---

### §2.8 — P2-B: Slide-In Animation for New `MessagePanel`

**Problem.** New `MessagePanel` widgets mount with an existing opacity fade-in (`_start_fade`/`_finish_fade` in `on_mount`). The widget appears at its final dimensions and fades in — a visibility toggle, not a motion. There is no vertical slide.

**Solution.** Replace the existing `_start_fade`/`_finish_fade` Python-driven fade with a CSS class-based mechanism that simultaneously animates both `opacity` and `margin` (all four sides together). The `margin` property (all-four shorthand) IS in Textual 8.2.3's `ANIMATABLE` set. `margin-top` alone is NOT — use `margin` shorthand.

**Implementation.**

1. **Remove `_start_fade` and `_finish_fade` from `MessagePanel.on_mount`** in `hermes_cli/tui/widgets.py`. Delete the three methods entirely:
   - `on_mount(self)` fade setup
   - `_start_fade(self)`
   - `_finish_fade(self)`

2. **TCSS — replace inline-style fade with CSS class fade:**
   ```css
   MessagePanel {
       margin: 1 0 0 0;
       transition: opacity 0.3s in_out_cubic, margin 0.2s out_cubic;
   }

   MessagePanel.--entering {
       opacity: 0.0;
       margin: 3 0 0 0;   /* pushed down 2 extra rows; transitions to 1 0 0 0 on class removal */
   }
   ```
   Using `margin` shorthand (all four values) ensures Textual's animation engine picks it up. The entering state has `margin-top: 3`; final state is `margin-top: 1`. The `0.2s out_cubic` easing gives a decelerating slide-up that matches the opacity fade duration.

3. **In `OutputPanel.new_message`**, apply `--entering` before mounting and schedule its removal:
   ```python
   def new_message(self, user_text: str = "") -> MessagePanel:
       panel = MessagePanel(user_text=user_text)
       panel.add_class("--entering")
       self.mount(panel, before=self.live_line)
       self.call_after_refresh(lambda: panel.remove_class("--entering"))
       return panel
   ```
   Removing `--entering` on the first refresh tick triggers the CSS transition immediately (opacity 0→1, margin 3→1 over 0.2–0.3s).

4. **`MessagePanel` is modified** (both `on_mount` cleanup and `OutputPanel.new_message` change). Add `hermes_cli/tui/widgets.py` to the §3.2 table for §2.8.

**Test plan.**
- `new_message()` → returned `MessagePanel` has `--entering` class immediately after mount.
- After `call_after_refresh`: `--entering` class is removed (verified in next event tick).
- `MessagePanel` CSS: `transition` property includes both `opacity` and `margin`.
- `MessagePanel.--entering` CSS: `opacity: 0.0` and `margin: 3 0 0 0`.
- Final mounted state: `margin: 1 0 0 0`, no `--entering` class (no layout regression).
- `_start_fade`, `_finish_fade` are no longer defined on `MessagePanel`.

**Acceptance criteria.**
- New `MessagePanel` slides up + fades in (CSS transition, not Python `set_timer`).
- `_start_fade` and `_finish_fade` methods are removed.
- Final layout position is `margin: 1 0 0 0` (identical to pre-spec behavior).
- `margin` shorthand used (not `margin-top`) to comply with Textual 8.2.3 `ANIMATABLE`.

---

### §2.9 — P2-C: Density Compact CSS Class

**Problem.** The TUI has a single density level. On 80-column or 24-line terminals, the standard padding feels cramped with no mitigation. On ultra-wide terminals the same spacing feels sparse.

**Solution.** A `density-compact` CSS class on `HermesApp` that strips all cosmetic padding and margins. Toggle via `/compact` slash command or `HERMES_DENSITY=compact` env var. CSS-only: no widget logic changes.

**Note on structural CSS convention:** The project convention in `hermes.tcss` says structural properties (height, overflow) belong in `DEFAULT_CSS`. `max-height` is structural. The `ToolBodyContainer CopyableRichLog { max-height: 20 }` override in compact mode is an intentional exception — it is a *density-driven capacity constraint*, not a layout-flow structural property, and belongs in the TCSS density block alongside the other compact overrides.

**Implementation.**

1. **TCSS additions at end of `hermes.tcss`:**
   ```css
   /* --- Density: compact mode --- */
   HermesApp.density-compact MessagePanel          { margin: 0; }
   HermesApp.density-compact ReasoningPanel        { margin: 0; }
   HermesApp.density-compact UserEchoPanel         { margin: 0; padding: 0 1; }
   HermesApp.density-compact StatusBar             { padding: 0; }
   HermesApp.density-compact HintBar               { padding: 0; }
   HermesApp.density-compact ImageBar              { padding: 0; }
   HermesApp.density-compact VoiceStatusBar        { padding: 0; }
   HermesApp.density-compact #input-row            { padding: 0; }
   HermesApp.density-compact ToolBodyContainer CopyableRichLog { max-height: 20; }
   ```

2. **`action_toggle_density` in `HermesApp`** (`hermes_cli/tui/app.py`):
   ```python
   def action_toggle_density(self) -> None:
       if self.has_class("density-compact"):
           self.remove_class("density-compact")
           self._flash_hint("Density: normal", 1.0)
       else:
           self.add_class("density-compact")
           self._flash_hint("Density: compact", 1.0)
   ```

3. **Register `/compact` in `HermesApp._handle_tui_command`** (not `cli.py` — TUI slash commands are dispatched here):
   ```python
   def _handle_tui_command(self, command: str) -> bool:
       stripped = command.strip()
       ...
       if stripped == "/compact":
           self.action_toggle_density()
           return True
       ...
   ```

4. **Read `HERMES_DENSITY` in `HermesApp.on_mount`:**
   ```python
   import os as _os
   def on_mount(self) -> None:
       ...
       if _os.environ.get("HERMES_DENSITY", "").lower() == "compact":
           self.add_class("density-compact")
   ```

**Test plan.**
- `/compact` from input → `HermesApp` has `density-compact` class; `MessagePanel` margin is 0.
- Second `/compact` → `density-compact` removed; `MessagePanel` margin returns to `1 0 0 0`.
- `HERMES_DENSITY=compact` at startup → `density-compact` class added during `on_mount`.
- In compact mode, `StatusBar` padding is 0.
- In normal mode, `StatusBar` padding is `0 1` (no regression).

**Acceptance criteria.**
- `/compact` toggles density mode with hint flash.
- `HERMES_DENSITY=compact` respected at startup.
- All listed widgets lose padding/margin in compact mode.
- No widget logic changed; pure CSS + one action method.

---

### §2.10 — P2-D: Hover-Reveal Copy Button on Code Blocks

**Problem.** Code blocks in agent output have no visual "copy this block" affordance except via right-click. Claude.ai, VS Code, and GitHub all show a `⎘` button on hover — it is now a universal expectation.

**Solution.** A `CopyableBlock` wrapper widget. The `⎘` button is positioned using `layer: overlay` + `offset` rather than `dock: right`, because `dock: right` inside a `height: auto` parent is a known Textual 8.x bug that can collapse parent height to zero.

**Implementation.**

1. **New widget `CopyableBlock` in `hermes_cli/tui/widgets.py`:**
   ```python
   class CopyableBlock(Widget):
       """Wraps CopyableRichLog with a hover-reveal ⎘ copy button.

       Uses layer+offset for the button instead of dock:right to avoid
       the Textual 8.x bug where dock:right in height:auto collapses
       parent height to 0.
       """

       DEFAULT_CSS = """
       CopyableBlock {
           height: auto;
           layers: default overlay;
       }
       CopyableBlock CopyableRichLog {
           height: auto;
       }
       CopyableBlock > #copy-btn {
           layer: overlay;
           display: none;
           offset-x: 100%;   /* push to right edge of parent via percentage offset */
           offset: -3 0;     /* then nudge 3 chars left so it sits inside the border */
           width: 3;
           height: 1;
       }
       CopyableBlock:hover > #copy-btn {
           display: block;
       }
       """
       # Note: NO dock: right on #copy-btn. dock:right + layer:overlay together
       # are contradictory: offset:-3 0 would push a docked-right widget 3 cols
       # PAST the right edge (off-screen). Use offset-x:100% to reach the right
       # edge, then offset:-3 0 to inset 3 chars. The layer:overlay ensures the
       # button does not participate in the parent's layout flow height calculation.

       def compose(self) -> ComposeResult:
           yield CopyableRichLog(markup=False, highlight=False, wrap=True)
           yield Static("⎘", id="copy-btn")

       @property
       def log(self) -> CopyableRichLog:
           return self.query_one(CopyableRichLog)

       def on_click(self, event: Any) -> None:
           # Use .id string comparison rather than identity check (is) to guard
           # against Textual replacing the Static node during reactive updates.
           if getattr(event.widget, "id", None) == "copy-btn":
               text = self.log.copy_content()
               try:
                   self.app._copy_text_with_hint(text)
               except Exception:
                   pass
               event.prevent_default()
   ```

   **Note on `layer: overlay` positioning:** `#copy-btn` uses `layer: overlay` (declared in `CopyableBlock`'s `layers:` property) and is positioned via `offset` only. No `dock:` is used. In Textual 8.x, `offset-x: 100%` is a percentage offset relative to the parent's width, which achieves right-edge alignment without `dock: right`. The `offset: -3 0` then insets 3 chars to account for the button width, placing the `⎘` flush with the right border. Validate the exact pixel offset in a fixture test; if `offset-x: 100%` is not supported in Textual 8.2.3, substitute `offset: <computed_right_edge_x> 0` captured in a `watch_size` handler.

2. **TCSS — visual styling in `hermes.tcss`** (structural properties stay in `DEFAULT_CSS` above):
   ```css
   CopyableBlock > #copy-btn {
       color: $text-muted 60%;
       background: $surface;
   }
   CopyableBlock > #copy-btn:hover {
       color: $accent;
       background: $surface;
   }
   ```
   The `DEFAULT_CSS` version of these color rules is intentionally omitted (colors are visual, TCSS wins by precedence). Only structural rules (`display: none`, layer, offset, width, height) live in `DEFAULT_CSS`.

3. **Update `MessagePanel.__init__` and `compose`** in `hermes_cli/tui/widgets.py`:

   Current `__init__` pre-allocates:
   ```python
   self._response_log = CopyableRichLog(markup=False, highlight=False, wrap=True,
                                        id=f"response-{self._msg_id}")
   ```
   New form:
   ```python
   self._response_block = CopyableBlock(id=f"response-block-{self._msg_id}")
   ```
   The `id` is placed on `CopyableBlock`; the inner `CopyableRichLog` has no external ID.

   Update `compose()` to yield `self._response_block`.

   Update the `response_log` property:
   ```python
   @property
   def response_log(self) -> CopyableRichLog:
       return self._response_block.log
   ```
   This is a transparent delegation — all existing callers that do `msg.response_log.write(...)` continue to work unchanged.

4. **Verify `_safe_widget_call` and other `isinstance(rl, CopyableRichLog)` checks** still resolve correctly through the delegation.

**Test plan.**
- Mouse over `MessagePanel` response: `#copy-btn` becomes `display: block` (`:hover` CSS fires).
- Mouse leaves response: `#copy-btn` `display: none`.
- Click `#copy-btn`: `_copy_text_with_hint` called with `log.copy_content()`.
- Right-click context menu still works on `CopyableBlock` (no regression).
- `msg.response_log` returns a `CopyableRichLog` instance (delegation property).
- `CopyableBlock` parent height equals `CopyableRichLog` height (no collapse).
- `#copy-btn` does not appear in `--entering` MessagePanel (CSS specificity order is fine: `display: none` in `DEFAULT_CSS` wins until hover).

**Acceptance criteria.**
- `⎘` button visible on hover, hidden otherwise.
- Click copies block content and flashes hint.
- No parent height collapse (verify with targeted test).
- `response_log` property returns `CopyableRichLog` — all callers unaffected.
- Right-click menu unaffected.

---

## 3. Cross-Cutting Concerns

### 3.1 Test coverage requirements

| Section | Min tests | Key scenarios |
|---|---|---|
| §2.1 (ctrl+r) | 5 | open via r, open via f, guard vs completion overlay (r), guard vs completion overlay (f), placeholder text |
| §2.2 (OSC 8) | 10 | wrap existing path, no-wrap nonexistent, disabled via env (lazy), forced via env, TERM=dumb→False, KITTY_WINDOW_ID→True, VTE_VERSION→True, non-numeric VTE_VERSION→no-raise, plain-lines clean, Kitty via xterm-kitty |
| §2.3 (debounce) | 4 | single fire on burst, immediate after pause, slash unaffected, timer cancel on hide |
| §2.4 (chevron phases) | 8 | file phase, shell phase, stream phase, done flash timing, error phase priority, error not overwritten by done, `--busy` never added, only-one-class invariant |
| §2.5 (compaction bar) | 6 | threshold at 0.5, color at 0.7, color at 0.8, color at 0.95, reset to 0, hint flash once |
| §2.6 (overlay focus) | 7 | focus moves on show, outline visible, focus returns on dismiss, keys work, CountdownMixin tick still fires, guard on agent-running, semantic border unchanged |
| §2.7 (did you mean) | 4 | valid subsequence match, no match, single-char guard, duration difference |
| §2.8 (slide-in) | 4 | --entering class on mount, class removed after refresh, final margin, `_start_fade` gone |
| §2.9 (density) | 4 | toggle on, toggle off, env var, MessagePanel margin in compact |
| §2.10 (copy button) | 5 | visible on hover, hidden off hover, click copies, right-click unaffected, no height collapse |

**Total new tests: ≥ 57.** All in `tests/tui/test_ux_gaps.py`.

### 3.2 Files modified

| File | Sections |
|---|---|
| `hermes_cli/tui/app.py` | §2.1, §2.4, §2.5, §2.6, §2.9 |
| `hermes_cli/tui/input_widget.py` | §2.3, §2.7 |
| `hermes_cli/tui/widgets.py` | §2.5, §2.6, §2.8, §2.10 |
| `hermes_cli/tui/hermes.tcss` | §2.1 (placeholder — no TCSS change), §2.4, §2.6, §2.8, §2.9, §2.10 |
| `hermes_cli/tui/osc8.py` | §2.2 (new file) |
| `hermes_cli/tui/osc52_probe.py` | §2.2 (doc comment) |
| `cli.py` | §2.4 (error phase wire-up) |
| `tests/tui/test_ux_gaps.py` | all (new test module) |

### 3.3 Merge order

Sections are independently mergeable. Suggested order for lowest conflict risk:
1. §2.3 (debounce) — `input_widget.py` only.
2. §2.7 (did you mean) — `input_widget.py` only, after §2.3.
3. §2.1 (ctrl+r guard + placeholder) — `app.py` only.
4. §2.9 (density) — `app.py` + TCSS.
5. §2.2 (OSC 8) — new file + small `widgets.py` touch.
6. §2.4 (chevron phases) — `app.py` + TCSS + `cli.py`.
7. §2.6 (overlay focus) — `app.py` + `widgets.py` + TCSS.
8. §2.5 (compaction bar) — `widgets.py` + `app.py` + TCSS.
9. §2.8 (slide-in) — `widgets.py` + TCSS; removes `_start_fade`/`_finish_fade`.
10. §2.10 (copy button) — `widgets.py` + TCSS; most invasive, goes last.

### 3.4 Non-goals

- Multi-line input (TextArea) — separate spec.
- Inline image rendering (Kitty/Sixel) — separate spec.
- `ctrl+p` command palette — deferred; §2.1 covers the reverse-search gap.
- Full `F1` keybinding reference modal — deferred.

---

## 4. Acceptance Gate

**Before this spec is considered complete:**
- All ≥ 57 tests pass.
- `hermes.tcss` validates via Textual's CSS parser with no warnings.
- No existing tests regress (current baseline: 482 passing).
- Manual smoke test: start the TUI, run an agent turn that reads then writes a file. Verify:
  - Chevron transitions amber (file read) → amber (file write) → green flash (done) → cream (idle).
  - `/compact` reduces visible padding; second `/compact` restores it.
  - History overlay opens on both `ctrl+f` and `ctrl+r`.
  - `#input-rule` shows proportional fill if context window exceeds 50% during the session.
