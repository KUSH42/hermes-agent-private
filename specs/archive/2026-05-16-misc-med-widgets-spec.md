# Widgets / OutputPanel / Media — MED + LOW Remediation Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** `audit_2026-05-16_widgets.md` M-1, M-2, M-3, M-4, M-5, M-6 + L-3, L-5.
   (Widget L-1 `MessagePanel.teardown`, L-2 `swap_engine` fallback, L-4 `_mount_inline_media_widget` log are claimed by `2026-05-16-widgets-high-spec.md`; IMPLEMENTED 2026-05-16.)
**Test file:** `tests/tui/test_widgets_med_spec.py`
**Estimated tests:** ~10
**Dependency:** None — independent of the other misc-med sub-specs. M-3
   pairs naturally with the M3 `_live_anchor` migration but does not
   block on it.

---

## Summary

Closes the 8 remaining widget/media/output-panel issues from the
2026-05-16 audit. Three are behaviour bugs visible to users (M-1
zombie TGP image, M-2 dead JUMPED state, M-3 hardcoded anchor query),
two are doc/log polish (M-4 chroma spec self-contradiction, M-6
misleading log messages), one is thread-safety documentation (M-5),
and two are micro-polish (L-3 comment, L-5 doc dating). All edits in
`widgets/inline_media.py`, `widgets/output_panel.py`,
`widgets/thinking.py`, `app.py`, and two `docs/` files.

---

## M-1 — `InlineImage.watch_image(None)` does not delete the prior TGP image

### Problem

`widgets/inline_media.py:213-235`: when `new_image` is `None` (or a
load failure), the reset branch clears in-memory state
(`_tgp_seq`, `_tgp_placeholder_strips`, `_sixel_seq`,
`_halfblock_strips`) and resizes to 1 row, but never emits the TGP
delete escape for the previously transmitted image:

```python
# Current signature (single-parameter reactive watcher):
def watch_image(self, new_image: "Any") -> None:
    if new_image is None or get_inline_images_mode() == "off":
        self._tgp_seq = ""
        self._tgp_transmitted = False
        self._tgp_placeholder_strips = []
        # ... etc — never calls delete_sequence, never clears _image_id
        return
```

`self._image_id` stays non-None, and the image continues to render in
the terminal until `on_unmount` finally fires. Setting `image = None`
mid-session therefore looks broken (ghost image stays on screen).

### Fix

At the top of the reset branch, mirror the delete-sequence emit that
`_prepare_tgp` (and `on_unmount` at `inline_media.py:~310`) already use
for live cleanup. Implementer verifies the exact `delete_sequence(...)`
method name on the renderer protocol matches the call already used by
`on_unmount`; if the renderer exposes a different name (e.g.
`erase_image`), use that name here too:

```python
# Actual signature: def watch_image(self, new_image: "Any") -> None:
# (single-parameter form — Textual reactive watcher; NOT (self, _old, new_image))
def watch_image(self, new_image: "Any") -> None:
    if new_image is None or get_inline_images_mode() == "off":
        if self._image_id is not None:
            try:
                self._emit_raw(_get_renderer().delete_sequence(self._image_id))
            except Exception:
                _log.debug("InlineImage delete on watch_image(None) failed", exc_info=True)
            self._image_id = None
        self._tgp_seq = ""
        # ... rest unchanged
        return
```

The `try/except` guards against a stdout-write failure during reset;
the debug log satisfies CLAUDE.md "Every except block must
log/re-raise/comment".

### Tests (2)

- `test_watch_image_none_emits_delete_sequence` — construct
  `InlineImage` with `_image_id="kitty-42"`; assign
  `widget.image = None`; assert `_emit_raw` was called with the
  delete-sequence bytes returned by
  `_get_renderer().delete_sequence("kitty-42")`.
- `test_watch_image_none_clears_image_id` — same setup; after
  `image = None`, assert `widget._image_id is None`.

---

## M-2 — `OutputPanel.action_jump_to_abandoned` does not set `ScrollState.JUMPED`

### Problem

`widgets/output_panel.py:159-168`: the action scrolls via
`self.screen.scroll_to_widget(target)`, which mutates `scroll_y` and
triggers `watch_scroll_y`. The watcher only flips to
`ScrollState.PINNED` (within 1 line of `max_scroll_y`); otherwise it
leaves the state alone. The ANCHORED state in effect persists; the
JUMPED badge ("↑ jump · End to latest", render at line 744-745) is
never shown via this entry point. The tri-state enum's third value is
effectively dead through this code path.

### Fix

Set the state explicitly before/after the scroll:

```python
def action_jump_to_abandoned(self) -> None:
    target = self._next_abandoned_target()
    if target is None:
        return
    self.scroll_state = ScrollState.JUMPED
    self._last_scroll_origin = "jump_to_abandoned"
    self.screen.scroll_to_widget(target)
```

The order matters: set state before the scroll so the watcher does
not race the assignment. If `watch_scroll_y` overrides to `PINNED`
(target near the tail), that override stands; this only ensures the
JUMPED state is reachable when the target is mid-content.

### Behavior table

| Target position | Before fix | After fix |
|-----------------|-----------|-----------|
| Mid-content (not near tail) | ANCHORED (stale) | JUMPED |
| Near tail (within 1 line) | PINNED | PINNED (watcher overrides) |
| No target (`None` returned) | no-op | no-op |

### Tests (2)

- `test_jump_to_abandoned_sets_jumped_state` — mount OutputPanel with
  abandoned block mid-content; call `action_jump_to_abandoned`;
  assert `scroll_state == ScrollState.JUMPED`.
- `test_jump_to_abandoned_near_tail_pins` — abandoned block within 1
  line of `max_scroll_y`; call action; assert `scroll_state ==
  ScrollState.PINNED` (watcher override stands).

---

## M-3 — `_mount_inline_media_widget` ignores the canonical anchor helper

### Problem

`app.py:1624-1639`: hardcodes `before=output.query_one(ThinkingWidget)`
and swallows `NoMatches` into a silent return. The canonical anchor
surface is `OutputPanel._live_anchor()` defined at
`widgets/output_panel.py:362-376` — first present of (LiveLineWidget,
ThinkingWidget). Note: `docs/reference_output_panel_mount_order.md`
table line 22 still cites the raw `query_one(ThinkingWidget)` pattern;
the reference doc must be updated in the same commit as this fix (see
L-5 for the order). Source of truth for the canonical anchor is
`OutputPanel._live_anchor()` itself, not the (stale) reference doc.

If ThinkingWidget hasn't composed yet (early-turn races, test
contexts), no media widget mounts at all even though LiveLineWidget
is already present and would be a valid anchor.

### Fix

Replace the hardcoded query with the canonical helper. **The actual
method signature is `(self, kind: str, url: str)` — it creates the
widget internally** (confirmed at `app.py:1624-1639`). The full
replacement:

```python
def _mount_inline_media_widget(self, kind: str, url: str) -> None:
    """Mount InlineMediaWidget in output panel. Event-loop only."""
    from hermes_cli.tui.media_player import _inline_media_config
    from hermes_cli.tui.widgets import InlineMediaWidget
    cfg = _inline_media_config()
    if not cfg.enabled:
        return
    output = self.query_one(OutputPanel)
    anchor = output._live_anchor()
    if anchor is None:
        _log.debug("inline media mount: no live anchor available; skipping")
        return
    output.mount(InlineMediaWidget(url=url, kind=kind), before=anchor)
```

The existing two `except` branches (NoMatches, Exception) are replaced by
the `anchor is None` early-return and the `_log.debug` line.

Matches the existing `new_message` fallback at `output_panel.py:427-438`.

**Companion doc update (same commit):** edit
`docs/reference_output_panel_mount_order.md` table line 22 to cite
`_live_anchor()` as the canonical anchor (instead of
`query_one(ThinkingWidget)`). This keeps the reference doc and the
implementation in sync; L-5 depends on this being done first.

### Tests (2)

- `test_mount_inline_media_uses_live_anchor` — patch
  `OutputPanel._live_anchor` to return a mock widget; call
  `_mount_inline_media_widget("image", "http://example.com/x.png")`; assert
  `output.mount` was called with `before=<mock>`.
- `test_mount_inline_media_no_anchor_logs_and_returns` — patch
  `_live_anchor` to return `None`; call
  `_mount_inline_media_widget("image", "http://example.com/x.png")`; assert
  `output.mount` not called; assert `_log.debug` recorded "no live anchor available".

---

## M-4 — `spec_thinking_chroma_gradient.md` self-contradicts on `dim` prefix

### Problem

`docs/spec_thinking_chroma_gradient.md:35-51` contains:

- **Line 36 (divergence note):** "Shipped implementation: per-character
  sine sweep with row phase offset; OkLab interpolation between
  `_chroma_a_hex` and `_chroma_b_hex`; **dim prefix dropped**"
- **Line 51 (prose):** "The `dim` prefix is intentional ... keep it."

Shipped code at `widgets/thinking.py:323` builds
`Style(color=hex_color, bgcolor=bgcolor_str)` with no `dim` attribute.
The spec text is internally inconsistent; readers cannot tell which
clause is binding.

### Fix

Doc-only edit. Remove line 51 ("The `dim` prefix is intentional ...
keep it.") to match the divergence note. Allowed during the v3.6
freeze because the freeze targets `docs/concept.md`, not the chroma
spec.

### Tests (1)

- `test_spec_thinking_chroma_no_dim_contradiction` — read
  `docs/spec_thinking_chroma_gradient.md`; assert the substring
  "dim prefix is intentional" is absent and
  "dim prefix dropped" is present (regression guard for the
  contradiction).

---

## M-5 — `_LabelLine._effect` swap is unlocked

### Problem

`widgets/thinking.py:979-987, 1006-1017`: `ThinkingWidget._tick`
reassigns `self._label_line._effect` on STARTED→WORKING and
WORKING→LONG_WAIT transitions without taking
`self._label_line._lock`. The effect object is constructed with the
lock (line 366) and `_LabelLine.tick_label` reads `self._effect` from
any caller. Today only the single-threaded timer reads, so the race
is theoretical.

### Fix

Pick **(a) document event-loop-only and add an assertion**. Reasoning:
adding lock acquisition on every tick has measurable overhead; the
single-threaded timer invariant is stable and asserting it forward
catches the contract being violated by future code.

```python
# In ThinkingWidget._tick, before each _effect reassignment:
# event-loop-only invariant: timer is the sole reader of _effect.
# Lock not taken here; tick_label reads from the same event-loop thread.
assert threading.current_thread() is threading.main_thread(), \
    "_LabelLine._effect reassignment must happen on the event loop"
self._label_line._effect = new_effect
```

Hoist the comment to a module-level docstring at the top of
`_LabelLine` if a reviewer prefers fewer inline comments.

### Tests (1)

- `test_label_line_effect_swap_main_thread_only` — patch
  `hermes_cli.tui.widgets.thinking.threading.current_thread` (patching
  the importer module per `feedback_pathlib_patch_and_lazy_import.md`)
  to return a non-main thread object; trigger a tick that would swap
  `_effect`; assert `AssertionError` raised.

---

## M-6 — `_emit_raw` log messages misleading

### Problem

`widgets/inline_media.py:357-362`: `_emit_raw` writes a TGP escape to
stdout. Its `except` block logs `"InlineMedia video load failed"`,
which is wrong on three counts: this class handles still images, the
failure is a stdout write error, and the misleading message will
confuse anyone debugging a real load failure. Same pattern at
`inline_media.py:272-273` ("image load failed" for an
`_encode_tgp_placeholder` failure — actually an encode error).

### Fix

Correct both messages:

```python
# Line 362
_log.debug("InlineImage._emit_raw stdout write failed", exc_info=True)

# Line 273
_log.debug("InlineImage._prepare_tgp_async encode failed", exc_info=True)
```

### Tests (1)

- `test_emit_raw_log_message_correct` — patch `sys.stdout.write` to
  raise; call `widget._emit_raw(b"...")`; capture `_log.debug` calls;
  assert message contains `"stdout write failed"` and not `"video"`.

---

## L-3 — `_AnimSurface.render_line` exception swallow has misleading comment

### Problem

`widgets/thinking.py:301-303`: comment says "thinking content parse
failed" but the surrounding code renders a pre-built frame string
(no parsing happens here).

### Fix

Reword the comment to match what the code does:

```python
except Exception:
    # frame_lines slice/render failed; fall back to blank row
    _log.debug("_AnimSurface.render_line frame slice failed", exc_info=True)
    return Strip([])
```

### Tests (1)

- `test_anim_surface_render_line_comment_accurate` — `inspect.getsource`
  of `_AnimSurface.render_line`; assert source contains
  "frame_lines slice/render failed" and does not contain
  "thinking content parse failed".

---

## L-5 — `docs/project_output_pane_spec.md` undated, 20 lines

### Problem

The doc is described as "living reference" but lacks a changelog or
version. The TW-CHROMA + W-1..W-9 work landed since the 2026-04-12
write-up with no record.

### Fix

Pick **convert to pointer**. Reasoning: `reference_output_panel_mount_order.md`
is the more active doc and the audit cites it as canonical. **Ordering
note:** M-3 in this spec updates `reference_output_panel_mount_order.md`
table line 22 to cite `_live_anchor()` as the canonical anchor; this
L-5 redirect must land in the **same commit as M-3 or after**, never
before — otherwise the pointer lands referencing a stale table entry.

Replace the body of `docs/project_output_pane_spec.md` with:

```markdown
# OutputPanel — pane spec (REDIRECTED)

**Status:** Historical; superseded by `docs/reference_output_panel_mount_order.md`.

For the current OutputPanel mount/anchor contract and live-anchor
ordering, see `docs/reference_output_panel_mount_order.md`.

This file is retained as a redirect so older references resolve. Do
not edit content here — update the reference doc instead.

## Changelog

- 2026-05-16 — Converted to redirect; content migrated to
  `reference_output_panel_mount_order.md` (audit M-1 widget L-5 closure).
- 2026-04-12 — Initial write-up.
```

### Tests (0)

Doc-only edit; manual `grep` verification post-edit. No automated test.

---

## Implementation order

1. **M-4, L-3, L-5, M-6** — doc/log cosmetic batch. Single commit; no
   behaviour change.
2. **M-2** — JUMPED state fix. Single function in `output_panel.py`.
3. **M-1** — TGP delete on `watch_image(None)`. Single function in
   `inline_media.py`.
4. **M-3** — `_live_anchor` migration in `_mount_inline_media_widget`.
   Touches `app.py`.
5. **M-5** — `_LabelLine._effect` assertion + docstring.

---

## Test file layout

```python
# tests/tui/test_widgets_med_spec.py

class TestM1WatchImageNoneDeletesTgp: ...     # 2 tests
class TestM2JumpToAbandonedJumpedState: ...   # 2 tests
class TestM3MountInlineMediaLiveAnchor: ...   # 2 tests
class TestM4ChromaSpecNoContradiction: ...    # 1 test
class TestM5LabelLineEffectMainThread: ...    # 1 test
class TestM6EmitRawLogMessage: ...            # 1 test
class TestL3AnimSurfaceRenderLineComment: ... # 1 test
# Total: 10 tests
```

All tests use `_FakeInput`-style stubs from existing
`tests/tui/test_inline_media.py` and `test_output_panel.py`. M-3
requires a mounted OutputPanel; reuse the `_app_with_output_panel`
helper if present.
