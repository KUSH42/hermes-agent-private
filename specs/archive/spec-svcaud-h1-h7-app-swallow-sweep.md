# app.py Exception Discipline Sweep — SVCAUD-H1..H7

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** SVCAUD-H1..H7 (`audit_2026-05-03_services_lifecycle.md`)
**Test file:** `tests/tui/test_app_exception_discipline.py`
**Estimated tests:** 14

---

## Summary

`app.py` accumulated 7 `except Exception: pass` blocks that violate the
`.claude/CLAUDE.md` rule ("always wrong"). The hardening applied to
`services/*` (SVC-1..14) and worker bodies (WRK-1..9) never propagated to the
app-shell watchers and `_mount_*` helpers. All 7 fixes are mechanical: either
convert to a logged swallow or narrow the caught type.

No public API changes. No new state. All fixes are in
`hermes_cli/tui/app.py`.

Note: `app.py` uses `logger = logging.getLogger(__name__)` (line 150). Two
existing logging calls at L1362 and L1375 incorrectly reference `_log`
(undefined); those are latent `NameError` bugs fixed as collateral while
touching the function.

---

## Issues

### H1 — `app.py:1425` `_mount_inline_media_widget` outer swallow

**Problem:** `_mount_inline_media_widget` has an inner try/except for
`NoMatches` on `query_one(ToolPendingLine)` (correct), then wraps the entire
outer block (including `query_one(OutputPanel)` and both `mount` calls) in
`except Exception: pass`. Any real mount failure (detached widget, missing app,
wrong container) disappears with zero trace.

**Fix:**
```python
# before
        except Exception:
            pass

# after
        except Exception:
            logger.exception("_mount_inline_media_widget: mount failed")
```

**Behavior table:**

| Error | Before | After |
|---|---|---|
| `NoMatches` (inner — `query_one(ToolPendingLine)`) | handled silently — correct | unchanged |
| `query_one(OutputPanel)` raises (outer block) | silently dropped | logged at ERROR with traceback |
| `mount()` failure on either branch (outer block) | silently dropped | logged at ERROR with traceback |

**Test:** `test_mount_inline_media_widget_logs_on_exception` — patch the
fallback `output.mount(widget)` call (side-effect after inner `NoMatches`) to
raise `RuntimeError`; assert `logger.exception` called with `"mount failed"`.

---

### H2 — `app.py:1502` emoji mount loop swallow

**Problem:** Inside a `for m in _EMOJI_RE.finditer(text)` loop over emoji
matches, `except Exception: pass` swallows mount failures when attaching
`InlineImage` or animated emoji widgets to the message panel — user sees
missing emoji graphics, no diagnostic, loop silently continues.

**Fix:**
```python
# before
            except Exception:
                pass

# after
            except Exception:
                logger.warning(
                    "image replay mount failed for entry %r", entry, exc_info=True
                )
                continue
```

(`continue` is the existing implicit behaviour; making it explicit is
documentation only.)

**Test:** `test_image_replay_mount_logs_on_exception` — patch `panel.mount` to
raise `RuntimeError` on the second call; assert `logger.warning` called with a
message containing `"image replay mount failed"` and the `entry` object as the
`%r` argument; assert the loop continues and processes the remaining entries.

---

### H3 — `app.py:1515` `watch_yolo_mode` swallow

**Problem:** `watch_yolo_mode` queries `#input-chevron`. `query_one` can raise
`NoMatches` legitimately during teardown — but `except Exception` is too broad
and masks CSS-swap bugs permanently.

**Fix — two-clause replace:**
```python
# before
        except Exception:
            pass

# after
        except NoMatches:
            pass  # chevron not yet mounted or already unmounted
        except Exception:
            logger.warning("watch_yolo_mode: CSS swap failed", exc_info=True)
```

**Tests:**
- `test_watch_yolo_mode_logs_non_no_matches` — patch `query_one` to raise
  `ValueError`; assert `logger.warning` called with `"CSS swap failed"`.
- `test_watch_yolo_mode_no_matches_silent` — patch `query_one` to raise
  `NoMatches`; assert `logger.warning` not called.

---

### H4 — `app.py:1532, 1539, 1548` `watch_focused` three swallows

**Problem:** Three consecutive `except Exception: pass` blocks compute
`zone_name`. Real bugs in `is_ancestor_of`, import failures, or attribute
errors silently kill the D-3 first-entry hint for the affected zone. Each
block has a distinct expected-failure mode:

- L1532: `ImportError` from inline `from hermes_cli.tui.input_widget import …`
- L1539: `NoMatches` from `query_one(OutputPanel)` before panel mounts
- L1548: `ImportError` from inline `from hermes_cli.tui.tool_panel import …`
  (`query(_TP)` iterates an empty result when `_TP` is absent — it does **not**
  raise `NoMatches`)

**Fix — narrow each clause:**
```python
# L1532 block
        except ImportError:
            pass  # input_widget not available — compose zone detection skipped
        except Exception:
            logger.warning("watch_focused: compose zone detect failed", exc_info=True)

# L1539 block
        except NoMatches:
            pass  # OutputPanel not yet mounted
        except Exception:
            logger.warning("watch_focused: output zone detect failed", exc_info=True)

# L1548 block
        except ImportError:
            pass  # tool_panel not available — tool zone detection skipped
        except Exception:
            logger.warning("watch_focused: tool zone detect failed", exc_info=True)
```

**Tests:**
- `test_watch_focused_compose_zone_import_error` — patch inline import to raise
  `ImportError`; assert no `logger.warning` call, zone_name stays `None`.
- `test_watch_focused_compose_zone_unexpected_error_logs` — patch inline import
  to succeed then `isinstance` to raise `RuntimeError`; assert
  `logger.warning` called with `"compose zone detect failed"`.
- `test_watch_focused_output_zone_no_matches_silent` — patch `query_one` to
  raise `NoMatches`; assert no `logger.warning` call.
- `test_watch_focused_output_zone_unexpected_error_logs` — patch `query_one` to
  raise `RuntimeError`; assert `logger.warning` called with `"output zone
  detect failed"`.
- `test_watch_focused_tool_zone_import_error_silent` — patch `from
  hermes_cli.tui.tool_panel import …` to raise `ImportError`; assert no log.
- `test_watch_focused_tool_zone_unexpected_error_logs` — patch `is_ancestor_of`
  to raise `AttributeError`; assert `logger.warning` called with `"tool zone
  detect failed"`.

---

### H5 — `app.py:1603` drawbraille turn-complete signal swallow

**Problem:** Both `self.query_one(DrawbrailleOverlay)` and `ov.signal("complete")`
are wrapped in a single `except Exception: pass`. `NoMatches` is expected from
either call when the overlay is disabled — but any other error silently kills
the animation heat cue permanently.

**Fix:**
```python
# before
            except Exception:
                pass

# after
            except NoMatches:
                pass  # DrawbrailleOverlay disabled or not in DOM
            except Exception:
                logger.debug("drawbraille signal failed", exc_info=True)
```

**Tests:**
- `test_turn_complete_drawbraille_no_matches_silent` — patch
  `self.query_one(DrawbrailleOverlay)` to raise `NoMatches`; assert no log call.
- `test_turn_complete_drawbraille_other_logs` — patch `ov.signal` to raise
  `RuntimeError`; assert `logger.debug` called with `"drawbraille signal
  failed"`.

---

### H6 — `app.py:1762` OSC progress outer swallow

**Problem:** `_osc_progress_update` imports and calls
`osc_progress_start/end`. The inner emitters already catch `OSError` with
debug log. The outer `except Exception: pass` only catches programmer errors
(wrong dict shape, import failure) — silenced with no trace.

**Fix:**
```python
# before
        except Exception:
            pass

# after
        except Exception:
            logger.debug("_osc_progress_update: dispatch failed", exc_info=True)
```

**Test:** `test_osc_progress_update_logs_on_exception` — patch
`osc_progress_start` to raise `AttributeError`; assert `logger.debug` called
with `"dispatch failed"`.

---

### H7 — `app.py:1365` `_apply_model_inline` inner swallow

**Problem:** Inner fallback `self.status_model = name` is wrapped in
`except Exception: pass`. If even the display-side fallback fails, the
status model de-syncs with zero trace. Additionally, the outer except at L1362
references `_log` (undefined in this module); fix both while touching the
function.

**Fix:**
```python
# L1362 — fix latent NameError in outer block (collateral)
            _log.debug(...)  →  logger.debug(...)

# L1365 — bare swallow → logged
            except Exception:
                pass

            # after
            except Exception:
                logger.warning(
                    "_apply_model_inline: status_model fallback failed", exc_info=True
                )
```

Also fix L1375 `_log.debug` → `logger.debug` (same function, same latent bug).

**Test:** `test_apply_model_inline_fallback_logs` — patch `self.status_model`
setter to raise `AttributeError`; assert `logger.warning` called with
`"fallback failed"`.

---

## MEDs deferred to follow-up

The 14 MED findings span `services/commands.py`, `services/context_menu.py`,
`services/io.py`, `session_manager.py`, `session_state.py`,
`headless_session.py`. All are comment additions or narrow-exception fixes —
no logic changes. They do not block any criterion and can land in a separate
one-liner sweep PR.

---

## Implementation order

All 7 HIGHs are independent and in one file — implement in line-number order
to keep diffs localised.

1. H7 (L1365) — innermost nested swallow (also fix L1362/L1375 `_log` → `logger`)
2. H1 (L1425) — mount outer swallow
3. H2 (L1502) — image replay loop
4. H3 (L1515) — watch_yolo_mode
5. H4 (L1532/1539/1548) — watch_focused triple
6. H5 (L1603) — drawbraille signal
7. H6 (L1762) — OSC progress

---

## Acceptance criteria

- [ ] `grep -n "except Exception: pass" hermes_cli/tui/app.py` returns 0 results
  for all 9 targeted occurrences across the 7 issues (L1365, L1425, L1502,
  L1515, L1532, L1539, L1548, L1603, L1762)
- [ ] `grep -n "\b_log\b" hermes_cli/tui/app.py` returns 0 results (all `_log`
  references replaced with `logger`)
- [ ] All 14 new tests pass
- [ ] `python3 -c "from hermes_cli.tui.app import HermesApp; print('OK')"` exits 0
- [ ] No existing targeted tests regress
