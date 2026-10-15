# Inline Media — Prose-split image placement

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** Inline images appear at end of assistant message instead of adjacent to `MEDIA: <path>` tag
**Test file:** `tests/tui/test_inline_media_prose_split.py`
**Estimated tests:** 16

---

## Summary

When a model emits `MEDIA: /path/img.png` in prose, the image currently mounts in
`OutputPanel` before `LiveLineWidget` — visually after the entire `MessagePanel`.
This spec splits the prose at the `MEDIA:` line so the image appears immediately
below it, with any subsequent prose continuing under the image. The raw `MEDIA:`
tag line is suppressed from the rendered text; only the image widget is shown.

Architecture: `MessagePanel` gains `insert_inline_media(path)` which mounts
`InlineImage` + a new trailing `CopyableBlock` as children; `ResponseFlowEngine`
gains a `_inline_media_callback` that calls this and redirects `_prose_log` to
the new block's log.

---

## IMD-1 — `_scan_media_urls` does not suppress the `MEDIA:` tag line from prose

### Problem

`process_line` calls `_scan_media_urls(raw)` then continues to route `raw` through
`_dispatch_normal_state` which writes it to prose. The rendered message shows the
raw path string followed by the image widget appended at end of message.

`response_flow.py:2173`
```python
if self._state == "NORMAL" and self._mount_media_callback is not None:
    self._scan_media_urls(raw)   # fires callback but returns None
# ... line still written to prose below
```

### Fix

Change `_scan_media_urls` to return `bool` — `True` when a `MEDIA:` image line was
consumed (= should be suppressed from prose). `process_line` returns early on
`True`.

```python
# response_flow.py — process_line (line ~2173)
if self._state == "NORMAL" and (
    self._mount_media_callback is not None
    or self._inline_media_callback is not None
):
    if self._scan_media_urls(raw):
        return          # MEDIA: image line consumed — do not write to prose
```

```python
# response_flow.py — _scan_media_urls return type: bool
def _scan_media_urls(self, line: str) -> bool:
    ...
    m = _MEDIA_EXTRACT_RE.match(line.strip())
    if m:
        image_path = m.group(1).strip()
        if (
            _Path(image_path).suffix.lower() in _IMAGE_EXTS
            and image_path not in self._emitted_media_urls
        ):
            self._emitted_media_urls.add(image_path)
            if self._inline_media_callback is not None:
                self._inline_media_callback(image_path)
                return True        # consumed; caller skips prose write
            elif self._mount_media_callback is not None:
                self._mount_media_callback("image", image_path)
                # fallback path (no split): NOT consumed — line still renders
    # youtube/video/audio: URLs are prose content, never suppressed
    cfg = _inline_media_config()
    ...  # existing logic unchanged
    return False
```

Note: `_inline_media_callback` takes priority over `_mount_media_callback` for
image kind. YouTube/video/audio never set `_inline_media_callback` and are never
suppressed.

### Behavior table

| Trigger | `_inline_media_callback` set? | Outcome |
|---------|-------------------------------|---------|
| `MEDIA: /img.png` | Yes, callback succeeds | Line suppressed, image split-mounted in MessagePanel |
| `MEDIA: /img.png` | Yes, callback raises | Line suppressed (already added to `_emitted_media_urls`), image not mounted; prose continues on old log |
| `MEDIA: /img.png` | No | Line written to prose, image end-mounted via `_mount_media_callback` (old behavior) |
| `https://youtube.com/...` | Either | Line written to prose, video widget mounted |
| `see screenshot.png` | Either | Line written (bare path — not `MEDIA:` prefix, no match) |

---

## IMD-2 — `ResponseFlowEngine` has no `_inline_media_callback` field

### Problem

The engine only has `_mount_media_callback` (generic kind-dispatch). We need a
dedicated callback for the inline-split path so the engine can update its own
`_prose_log` reference after the split.

### Fix

Add `_inline_media_callback: Callable[[str], None] | None` to `_init_fields` and
clear it in `teardown()`.

```python
# response_flow.py — _init_fields
self._inline_media_callback: "Callable[[str], None] | None" = None

# teardown
self._inline_media_callback = None
```

After `_inline_media_callback(image_path)` fires, the engine's `_prose_log` must
point to the new block's log. The callback is constructed in
`MessagePanel.on_mount` as a closure that calls `mp.insert_inline_media(path)` and
updates `engine._prose_log` directly (see IMD-3 and IMD-4).

---

## IMD-3 — `MessagePanel` cannot split prose in-place for inline media

### Problem

`MessagePanel` has no method to mount a media widget and a trailing prose block
as adjacent children. Prose is always written to `_response_block.log`, which
is a fixed reference at engine init time. An image mounted as the last child of
`MessagePanel` still appears below all prose (including text written after the
image is mounted).

### Fix

Add `insert_inline_media(image_path: str) → CopyableRichLog` to `MessagePanel`:

```python
# message_panel.py
def insert_inline_media(self, image_path: str) -> "CopyableRichLog":
    """Mount image + new trailing prose block; return the new block's log.

    Caller (ResponseFlowEngine via _inline_media_callback) must redirect
    _prose_log to the returned log so subsequent prose goes to the new block.
    """
    from hermes_cli.tui.widgets.inline_media import InlineImage
    img = InlineImage(image=image_path, max_rows=24)
    self.mount(img)
    new_block = CopyableBlock(
        id=f"prose-{self._msg_id}-{len(self._prose_blocks)}",
        _log_id=f"prose-log-{self._msg_id}-{len(self._prose_blocks)}",
    )
    self._prose_blocks.append(new_block)
    self._active_prose_block = new_block
    self.mount(new_block)
    return new_block.log
```

Resulting DOM per split:
```
MessagePanel
  _response_rule
  _response_block           ← prose before MEDIA: tag
  InlineImage               ← image N
  prose-<id>-1 (CopyableBlock)  ← prose after image N
  [InlineImage …]           ← if another MEDIA: follows
  [prose-<id>-2 …]
```

---

## IMD-4 — `MessagePanel.on_mount` does not wire `_inline_media_callback`

### Problem

`on_mount` currently wires `_mount_media_callback` (generic, fires for all kinds).
The engine has no mechanism to redirect `_prose_log` after a split.

### Fix

In `on_mount`, after wiring `_mount_media_callback`, also wire
`_inline_media_callback` as a closure that:
1. Calls `mp.insert_inline_media(path)` (event-loop safe — on_mount is event-loop)
2. Updates `engine._prose_log` and the CHR-1 backref tracking

```python
# message_panel.py — on_mount (after existing _mount_media_callback wiring)
if engine is not None:
    mp = self
    def _do_inline_media(path: str) -> None:
        try:
            new_log = mp.insert_inline_media(path)
        except Exception:
            _log.warning("insert_inline_media failed: path=%s", path, exc_info=True)
            return
        # Mirror _sync_prose_log switch sequence (response_flow.py:1649-1676).
        old_log = engine._prose_log
        # CHR-1: snapshot frozen reflow data to old log so it can self-reflow on
        # resize after _response_engine is cleared. Only needed when the old
        # segment contains HRs or footnote dividers.
        if (engine._hr_logical_indices or engine._footnote_divider_indices) and not getattr(old_log, "_inline_lines", None):
            from hermes_cli.tui.response_flow import _FrozenReflowState
            old_log._frozen_reflow = _FrozenReflowState(
                engine._log_texts,
                engine._log_plains,
                engine._hr_logical_indices,
                engine._footnote_divider_indices,
            )
        # Reset tracking state BEFORE pointing at new log (matches _sync_prose_log order).
        engine._reset_log_state()
        # Clear old backref, point engine at new log.
        if getattr(old_log, "_response_engine", None) is engine:
            old_log._response_engine = None
        engine._tracked_prose_log = new_log
        engine._prose_log = new_log
        # Arm new backref and streaming guard (matches _sync_prose_log:1673-1676).
        new_log._response_engine = engine
        if hasattr(new_log, "set_streaming"):
            new_log.set_streaming(True)
    engine._inline_media_callback = _do_inline_media
```

Key ordering: `_reset_log_state()` is called **before** updating `_tracked_prose_log`
and `_prose_log` — matching the `_sync_prose_log` pattern at `response_flow.py:1661`.
`set_streaming(True)` defers reflow on the new log while streaming continues.

---

## IMD-5 — `_mount_inline_media_widget` image path still mounts in OutputPanel

### Problem

`app.py:_mount_inline_media_widget` mounts `InlineImage` in `OutputPanel` before
`_live_anchor()` for all image kinds. After IMD-3/4, images from `MEDIA:` prose
tags are handled by the `_inline_media_callback` path and never reach
`_mount_inline_media_widget`. However, if `_inline_media_callback` is absent (e.g.
tool-result images, post-completion replay), the fallback must still work.

### Fix

No change to `_mount_inline_media_widget` logic. The function keeps its current
OutputPanel-based mounting as the fallback. The `_scan_media_urls` refactor in
IMD-1 ensures `_mount_inline_media_widget` is only called for images when
`_inline_media_callback` is absent.

Verify the discriminant:
```
_inline_media_callback set (streaming prose) → IMD-3 split path, OutputPanel untouched
_inline_media_callback absent (tool result, replay) → _mount_media_callback → OutputPanel
```

---

## Tests

All in `tests/tui/test_inline_media_prose_split.py`.

| Test | Asserts |
|------|---------|
| `test_media_line_suppressed_from_prose` | `MEDIA: /img.png` line not in prose log after `process_line` with `_inline_media_callback` set |
| `test_media_line_written_when_no_split_callback` | `MEDIA: /img.png` line IS in prose log when only `_mount_media_callback` set |
| `test_youtube_line_not_suppressed` | YouTube URL line always reaches prose |
| `test_insert_inline_media_dom_order` | After `insert_inline_media`, DOM order: `_response_block` → `InlineImage` → new `CopyableBlock` |
| `test_insert_inline_media_returns_new_log` | Returned log is `new_block.log`, not `_response_block.log` |
| `test_insert_inline_media_updates_active_block` | `_active_prose_block` → new block after call |
| `test_multiple_splits_dom_order` | Two MEDIA: tags → two images, three prose blocks in order |
| `test_inline_media_callback_redirects_prose_log` | `engine._prose_log` is new block's log after callback fires |
| `test_inline_media_callback_clears_old_backref` | Old log's `_response_engine` is None after redirect |
| `test_inline_media_callback_sets_new_backref` | New log's `_response_engine` is engine after redirect |
| `test_reset_log_state_called_after_split` | `engine._logical_index == 0` after split (ring + index reset) |
| `test_scan_media_returns_true_on_image_consumed` | `_scan_media_urls` returns `True` when `_inline_media_callback` consumes image |
| `test_scan_media_returns_false_for_youtube` | Returns `False` for YouTube URL |
| `test_fallback_mount_media_callback_called_when_no_inline_cb` | `_mount_media_callback` fires for image when `_inline_media_callback` absent |
| `test_old_log_gets_frozen_reflow_when_has_hr` | Old log `_frozen_reflow` set when `_hr_logical_indices` non-empty at split time |
| `test_set_streaming_called_on_new_log` | `new_log.set_streaming(True)` called after split when method exists |

---

## Implementation order

1. IMD-2 (`_inline_media_callback` field) — no deps
2. IMD-3 (`insert_inline_media`) — no deps
3. IMD-1 (`_scan_media_urls` returns bool, consults `_inline_media_callback`) — depends on IMD-2
4. IMD-4 (`on_mount` wires callback, redirects `_prose_log`) — depends on IMD-2 + IMD-3
5. IMD-5 — verification only, no code change
