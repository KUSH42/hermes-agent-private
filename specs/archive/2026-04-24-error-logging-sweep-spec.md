# TUI — Error Logging Sweep Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** H-1, H-4, H-5, H-6, H-7, H-8, M-5 (from tui-audit-2026-04-24.md)
**Test file:** `tests/tui/test_error_logging_sweep.py`
**Estimated tests:** 24

---

## Summary

18 `except Exception/OSError/…: pass` blocks across 6 TUI modules swallow
failures silently. Users and developers get no signal when context-menu
actions fail, yt-dlp resolution dies, SDF baking crashes, or headless
session notifications are dropped. This spec adds `logger.warning/exception`
calls (and in lower-severity recovery paths, `logger.debug`) so failures
appear in the Textual log without changing any control-flow. Each affected
file gets `import logging` + `logger = logging.getLogger(__name__)` if not
already present.

---

## EL-1 — `_browse_types._is_in_reasoning` swallows ancestry errors

### Problem

`hermes_cli/tui/_browse_types.py:37-38`

```python
    except Exception:
        pass
```

`_is_in_reasoning` traverses widget ancestors to detect ReasoningPanel
descendants. Any Textual DOM exception (widget detached, import failure)
silently returns `False`, hiding the root cause.

### Fix

Add logger and downgrade swallow to debug:

```python
import logging
logger = logging.getLogger(__name__)

# in _is_in_reasoning:
    except Exception:
        logger.debug("_is_in_reasoning: ancestry check failed", exc_info=True)
```

### Tests (2)

- `test_is_in_reasoning_returns_false_on_exception` — use a `MagicMock()` widget;
  `type(widget).ancestors_with_self = PropertyMock(side_effect=RuntimeError)`;
  assert `_is_in_reasoning(widget)` returns `False` and `logger.debug` called
  with `exc_info=True`
- `test_is_in_reasoning_no_log_on_success` — use a `MagicMock()` widget whose
  `ancestors_with_self` yields a `MagicMock(spec=ReasoningPanel)` instance;
  assert return value is `True` and `logger.debug` not called

---

## EL-2 — `CompletionOverlay.on_mount` / `on_resize` / `_clear_highlighted_candidate`

### Problem

`hermes_cli/tui/completion_overlay.py:151, 163, 169-171`

Three `except Exception: pass` blocks:
1. `on_mount`: narrow-class application fails silently if `app.size` is unavailable at mount time
2. `on_resize`: `self.styles.max_height = avail` throws silently
3. `_clear_highlighted_candidate`: `self.app.highlighted_candidate = None` fails silently

### Fix

Add logger, downgrade to `logger.debug` (all three are expected fallback paths):

```python
import logging
logger = logging.getLogger(__name__)

# on_mount
    except Exception:
        logger.debug("CompletionOverlay.on_mount: narrow-class setup failed", exc_info=True)

# on_resize
    except Exception:
        logger.debug("CompletionOverlay.on_resize: max_height set failed", exc_info=True)

# _clear_highlighted_candidate
    except Exception:
        logger.debug("CompletionOverlay._clear_highlighted_candidate failed", exc_info=True)
```

### Tests (3)

- `test_on_mount_narrow_exception_logged` — mock `app.size` as
  `PropertyMock(side_effect=RuntimeError)` so `self.app.size.width` raises;
  assert `logger.debug` called with `exc_info=True` and overlay still mounts
  without propagating
- `test_on_resize_max_height_exception_logged` — use `patch.object(type(overlay.styles),
  "max_height", new_callable=PropertyMock, side_effect=TypeError)` to make the
  setter raise; assert `logger.debug` called with `exc_info=True`, no propagation
- `test_clear_highlighted_candidate_exception_logged` — use `patch.object(type(app),
  "highlighted_candidate", new_callable=PropertyMock, side_effect=AttributeError)` to make
  the setter raise; assert `logger.debug` called with `exc_info=True`, no propagation

---

## EL-3 — `HeadlessSession._get_branch` and `_on_complete` swallow silently

### Problem

`hermes_cli/tui/headless_session.py:109-110, 123-124`

```python
# _get_branch — line 109
    except Exception:
        return ""   # subprocess failure: no log, no signal

# _on_complete — line 123
    except Exception:
        pass        # notification drop: completely silent
```

`_get_branch` runs a git subprocess; any failure (no git, wrong cwd) returns
empty string with no trace. `_on_complete` sends an IPC notification when a
background session finishes; dropped notifications mean the TUI never learns
the session completed.

Note: lines 36-37 (`except OSError: pass` in `write()`) and 52-53
(`except OSError: pass` in `load_lines()`) already use specific exception
types; they only need logging added, not type narrowing.

### Fix

```python
import logging
logger = logging.getLogger(__name__)

# OutputJSONLWriter.write — line 36
    except OSError:
        logger.warning("HeadlessSession: failed to write output.jsonl", exc_info=True)

# OutputJSONLWriter.load_lines — line 52
    except OSError:
        logger.debug("HeadlessSession: failed to read output.jsonl", exc_info=True)

# _get_branch — line 109
    except Exception:
        logger.debug("HeadlessSession._get_branch: subprocess failed", exc_info=True)
        return ""

# _on_complete — line 123
    except Exception:
        logger.warning("HeadlessSession._on_complete: notification send failed", exc_info=True)
```

### Tests (4)

- `test_get_branch_logs_on_failure` — `patch("hermes_cli.tui.headless_session.subprocess.run",
  side_effect=OSError)`; assert `_get_branch()` returns `""` and `logger.debug` called
  with `exc_info=True`
- `test_on_complete_logs_on_notification_failure` — `patch("hermes_cli.tui.headless_session.send_notification",
  side_effect=OSError)`; assert `logger.warning` called with `exc_info=True`
- `test_write_logs_on_oserror` — `patch("hermes_cli.tui.headless_session.open",
  side_effect=OSError)`; assert `logger.warning` called with `exc_info=True`; confirm
  `writer._buf` still holds the appended entry
- `test_load_lines_logs_on_oserror` — use a `MagicMock(spec=Path)` for `writer._path`
  with `_path.exists.return_value = True` and `_path.read_text.side_effect = OSError`
  (class-level patch of `Path.read_text` does not affect mock instances; the mock
  side_effect approach is required); assert `logger.debug` called with `exc_info=True`;
  return value is `[]`

---

## EL-4 — `InlineImageCache` swallows render and cleanup failures

### Problem

`hermes_cli/tui/inline_prose.py:245-246, 266-267, 284-285`

```python
# TGP render path — line 245
    except Exception:
        return self._alt_strips(span), 0   # no log, user sees alt text silently

# PIL halfblock path — line 266
    except Exception:
        return self._alt_strips(span), 0   # PIL crash: silent fallback

# kitty delete sequence — line 284
    except Exception:
        pass   # stdout write failure: silent
```

All three are legitimate fallback paths (alt text for failed renders is
correct UX) but hiding the exception makes it impossible to diagnose
corrupted images or broken terminal capabilities.

### Fix

```python
import logging
logger = logging.getLogger(__name__)

# TGP path — line 245
    except Exception:
        logger.debug(
            "InlineImageCache: TGP render failed for span %r, using alt text",
            span.alt_text, exc_info=True,
        )
        return self._alt_strips(span), 0

# PIL halfblock path — line 266
    except Exception:
        logger.debug(
            "InlineImageCache: halfblock render failed for span %r, using alt text",
            span.alt_text, exc_info=True,
        )
        return self._alt_strips(span), 0

# kitty delete — line 284
    except Exception:
        logger.debug("InlineImageCache: kitty delete-image write failed", exc_info=True)
```

### Tests (3)

- `test_tgp_render_failure_returns_alt_strips_and_logs` —
  `patch("hermes_cli.tui.inline_prose.transmit_only_sequence", side_effect=RuntimeError)`;
  assert alt strips returned and `logger.debug` called with `exc_info=True`
- `test_halfblock_render_failure_returns_alt_strips_and_logs` —
  `patch("hermes_cli.tui.inline_prose.render_halfblock", side_effect=RuntimeError)`;
  assert alt strips returned and `logger.debug` called with `exc_info=True`
- `test_drop_entry_kitty_delete_failure_logged` —
  `patch.object(sys, "stdout", new=Mock(write=Mock(side_effect=OSError), flush=Mock()))`;
  (replaces `sys.stdout` for the duration of the call without touching pytest's capture);
  assert `logger.debug` called with `exc_info=True`, no propagation

---

## EL-5 — `ContextMenu` item actions swallow failures silently

### Problem

`hermes_cli/tui/context_menu.py:78-80, 90-91, 180-182, 247-250`

```python
# _ContextItem.on_click — line 78
    try:
        self._item.action()
    except Exception:
        pass   # user's action silently fails; menu closes as if nothing happened

# _ContextItem.on_click focus-restore — line 90
            except Exception:
                pass   # focus restore failure: silent

# ContextMenu.action_execute_selected — line 180
    try:
        items[self._selected_index]._item.action()
    except Exception:
        pass   # same problem via keyboard path

# ContextMenu.action_dismiss focus-restore — line 247
            except Exception:
                pass   # identical focus-restore pattern: silent
```

All four bare swallows leave failures invisible. The action paths (lines 78,
180) additionally give the user no feedback when a registered callback fails.

### Fix

Use `logger.exception` (preserves full traceback at ERROR level) and add a
`self.app.notify` call for user-visible feedback on action failures. Use
`logger.debug` for the two focus-restore fallbacks (expected / low-severity):

```python
import logging
logger = logging.getLogger(__name__)

# _ContextItem.on_click — line 78
    try:
        self._item.action()
    except Exception:
        logger.exception("ContextMenu: item action %r raised", self._item.label)
        try:
            self.app.notify(f"Action failed: {self._item.label}", severity="error", timeout=4)
        except Exception:
            logger.debug("ContextMenu: app.notify failed during action error report", exc_info=True)

# _ContextItem.on_click focus-restore — line 90
            except Exception:
                logger.debug("ContextMenu: focus restore to #input-area failed", exc_info=True)

# action_execute_selected — line 180
    try:
        items[self._selected_index]._item.action()
    except Exception:
        label = items[self._selected_index]._item.label
        logger.exception("ContextMenu: execute_selected action %r raised", label)
        try:
            self.app.notify(f"Action failed: {label}", severity="error", timeout=4)
        except Exception:
            logger.debug("ContextMenu: app.notify failed during execute_selected error report", exc_info=True)

# action_dismiss focus-restore — line 247
            except Exception:
                logger.debug("ContextMenu.action_dismiss: focus restore to #input-area failed", exc_info=True)
```

### Tests (6)

- `test_on_click_action_failure_logs_exception` — register action that raises;
  click item; assert `logger.exception` called with label in args
- `test_on_click_action_failure_notifies_user` — same setup; assert
  `app.notify` called with `severity="error"`
- `test_execute_selected_action_failure_logs_exception` — trigger via
  `action_execute_selected`; assert logger + notify
- `test_execute_selected_action_failure_still_dismisses` — assert `dismiss()`
  called even after action raises
- `test_focus_restore_failure_logged_debug` — call `_ContextItem.on_click`
  directly: set `_item.action` to a no-op (must not raise, or the focus-restore
  branch is never reached); set `app.query_one` with
  `side_effect=lambda q: MagicMock() if q is ContextMenu else (_ for _ in ()).throw(NoMatches())`
  so `query_one(ContextMenu)` succeeds but `query_one("#input-area")` raises;
  set `menu._prev_focus = None` so the `else` branch runs; assert `logger.debug`
  called with `exc_info=True`
- `test_action_dismiss_focus_restore_failure_logged` — call `ContextMenu.action_dismiss`
  directly: set `app.focused` to the menu instance itself (so `app.focused is self`
  is True and the focus block is entered); set `app.query_one` to raise `NoMatches`;
  assert `logger.debug` called with `exc_info=True`

---

## EL-6 — `_resolve_youtube_url` swallows yt-dlp failures

### Problem

`hermes_cli/tui/media_player.py:52-53`

```python
    except Exception:
        pass
return None
```

`_resolve_youtube_url` shells out to yt-dlp with a 20-second timeout. Any
failure (yt-dlp crash, network error, timeout) returns `None` with no trace.
The caller treats `None` as "not a YouTube URL" and plays the raw URL — which
usually fails immediately in mpv with a cryptic error.

### Fix

```python
import logging
logger = logging.getLogger(__name__)

    except Exception:
        logger.warning(
            "_resolve_youtube_url: yt-dlp failed for %r", url, exc_info=True
        )
return None
```

Also add debug logging to the config read fallback at line 76:

```python
# _inline_media_config — line 75-77
    except Exception:
        logger.debug("_inline_media_config: read_raw_config failed, using defaults", exc_info=True)
        d = {}
```

### Out of scope

Five additional bare `except Exception` blocks in `media_player.py` are
intentionally excluded from this sweep:

| Line | Location | Rationale |
|------|----------|-----------|
| 130 | `_start()` subprocess launch (`self._proc = None`) | mpv not installed is a known external condition; the widget layer handles `_proc = None` visually; a higher-level "failed to start player" surface belongs in a separate UX spec |
| 138 | `stop()` `self._proc.kill()` | `kill()` on teardown; process may already be dead; failure is always benign in teardown context |
| 189 | `_ipc_read()` socket read error (returns `None`) | Transient IPC errors during 4 Hz polling are common on brief socket glitches; logging every miss would flood the Textual log |
| 251 | `_get_youtube_thumb()` CDN fetch (returns `None`) | YouTube thumbnail download expected to fail on offline/firewalled systems; alt-text fallback is correct UX |
| 274 | `_extract_video_thumbnail()` ffmpeg first-frame | Already guarded by `shutil.which("ffmpeg")` before entry; failures from corrupted video are expected fallback paths |

### Tests (3)

- `test_resolve_youtube_url_logs_on_subprocess_failure` —
  `patch("hermes_cli.tui.media_player.subprocess.run", side_effect=subprocess.TimeoutExpired("yt-dlp", 20))`;
  assert `logger.warning` called with url in args and `exc_info=True`; return value is `None`
- `test_resolve_youtube_url_logs_on_generic_exception` —
  `patch("hermes_cli.tui.media_player.subprocess.run", side_effect=RuntimeError)`;
  assert `logger.warning` called with `exc_info=True`; return value is `None`
- `test_inline_media_config_logs_on_read_failure` —
  `patch("hermes_cli.tui.media_player.read_raw_config", side_effect=RuntimeError)`;
  assert `logger.debug` called with `exc_info=True`; returned `InlineMediaCfg` uses all defaults

---

## EL-7 — `_SDFBaker.bake` swallows rendering exception

### Problem

`hermes_cli/tui/sdf_morph.py:96-97`

```python
        except Exception:
            self.failed.set()
```

`_SDFBaker.bake` pre-renders SDF glyphs for the splash animation in a
background thread. Any failure (missing font, numpy error, PIL exception)
silently sets the `failed` event — the splash animation shows nothing and
falls back to a blank screen. The exception is never recorded anywhere.

### Fix

```python
import logging
logger = logging.getLogger(__name__)

        except Exception:
            logger.warning("_SDFBaker.bake: glyph baking failed; splash will fall back", exc_info=True)
            self.failed.set()
```

### Tests (3)

- `test_sdf_baker_bake_sets_failed_on_exception` —
  `patch.object(baker, "_bake_char", side_effect=RuntimeError)`;
  call `baker.bake(["A"])`; assert `baker.failed.is_set()` is True
- `test_sdf_baker_bake_logs_on_exception` — same patch; assert `logger.warning`
  called with `exc_info=True`
- `test_sdf_baker_bake_does_not_propagate` — same patch; assert no exception
  escapes `baker.bake(["A"])`

---

## Implementation order

1. **EL-7** (`sdf_morph`) — isolated background thread; zero callers to update
2. **EL-6** (`media_player`) — standalone module; easy to test with subprocess mock
3. **EL-1** (`_browse_types`) — pure helper function; trivial
4. **EL-3** (`headless_session`) — add logging to 4 existing handlers
5. **EL-4** (`inline_prose`) — add logging to 3 existing fallback returns
6. **EL-2** (`completion_overlay`) — 3 handlers in one widget
7. **EL-5** (`context_menu`) — most complex; adds `app.notify` call in two paths

---

## Test file layout

```python
# tests/tui/test_error_logging_sweep.py

class TestBrowseTypesIsInReasoning:   # 2 tests
class TestCompletionOverlayHandlers:  # 3 tests
class TestHeadlessSessionLogging:     # 4 tests
class TestInlineImageCacheLogging:    # 3 tests
class TestContextMenuActionFailure:   # 6 tests
class TestMediaPlayerLogging:         # 3 tests
class TestSDFBakerLogging:            # 3 tests

# Total: 24 tests
```

All tests use `unittest.mock.patch` for logger and target methods. No
full app run required — widget mocks or direct method calls only.
