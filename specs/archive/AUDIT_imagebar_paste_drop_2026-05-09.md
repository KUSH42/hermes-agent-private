# Audit — ImageBar / InlineImageBar / Copy-Paste / Drag-Drop

**Date:** 2026-05-09
**Branch:** feat/textual-migration
**Scope:** `hermes_cli/tui/widgets/inline_media.py`, `hermes_cli/tui/widgets/status_bar.py` (`ImageBar`), `hermes_cli/file_drop.py`, `hermes_cli/clipboard.py`, `hermes_cli/tui/clipboard_cache.py`, `hermes_cli/tui/osc52.py`, `hermes_cli/tui/services/theme.py` (copy path), `hermes_cli/tui/services/watchers.py` (`handle_file_drop` + `on_attached_images`), `hermes_cli/tui/services/context_menu.py` (`paste_into_input`), `hermes_cli/tui/input/widget.py` (`_on_paste`, `_on_key`), `hermes_cli/tui/app.py` (`on_paste`, `on_image_mounted`, `on_inline_image_bar_thumbnail_clicked`), `cli.py` paste/clipboard glue (`_try_attach_clipboard_image`, prompt_toolkit `c-v` / `escape v` / bracketed-paste handler).

This document reviews **behaviour, implementation, design, UX**. It is consolidated; spec drafts addressing each finding are listed at the end and intended to be split into independent specs in `/home/xush/.hermes/`.

---

## 0. Architecture map (current state)

```
┌──────────────────────────────────────────────────────────────────────────┐
│ INPUT-SIDE attachments (things the user is about to send)               │
│                                                                          │
│   user gesture                              wire path                    │
│   ───────────                               ─────────                    │
│   drag file onto terminal       ┐                                        │
│   paste path text               ├─→ file_drop.parse_dragged_file_paste / │
│   type & enter on a path        │   detect_file_drop_text                │
│                                 ↓                                        │
│                       HermesInput.FilesDropped message                   │
│                                 ↓                                        │
│                 WatchersService.handle_file_drop                         │
│                       (cwd-classify per path)                            │
│                       │            │                                     │
│                  image_paths   link_tokens                               │
│                       │            │                                     │
│              attached_images   inserted into input as path tokens        │
│              reactive list                                               │
│                       │                                                  │
│                       ↓ watch_attached_images                            │
│                ImageBar.update_images   ←  shows "📎 a.png, b.png" text  │
│                                            (one-shot shimmer on add)     │
│                                                                          │
│   Ctrl-V / paste image  (cli.py prompt_toolkit kb)                       │
│       └─ clipboard.save_clipboard_image(dest)  → cli._attached_images    │
│          (prompt_toolkit input bar — NOT the Textual TUI input bar.)     │
└──────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────────┐
│ OUTPUT-SIDE inline media (things the agent rendered into the OutputPanel)│
│                                                                          │
│  StreamingToolBlock → ImageMounted message → app.on_image_mounted        │
│                                              → InlineImageBar.add_image  │
│                                              (halfblock thumbnail row)   │
│                                                                          │
│  click thumbnail → ThumbnailClicked message → app scroll_to_widget       │
│                    (no remove, no dedupe, no clear)                      │
└──────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────────┐
│ COPY (everything the user copies out)                                    │
│   _svc_theme.copy_text_with_hint(text):                                  │
│       OSC 52 (osc52.write, 50 KB cap, tmux passthrough)                  │
│       + Textual app.copy_to_clipboard (pyperclip)                        │
│       + xclip fallback                                                   │
│       → flash "⎘  N chars copied"   (UNCONDITIONAL: see C1)              │
│                                                                          │
│   tool_panel/_actions.action_copy_html → also writes copy to             │
│       ~/.cache/hermes/clipboard/copy_<ts>.html (24 h retention)          │
└──────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────────┐
│ PASTE                                                                    │
│   Textual input pane    : HermesInput._on_paste                          │
│       1. parse_dragged_file_paste(text) → FilesDropped if matched        │
│       2. else flash hint "N chars pasted" (>80 chars), super().paste     │
│   Other widget focused  : app.on_paste — same drag detection             │
│   prompt_toolkit (legacy CLI) : bracketed-paste handler                  │
│       1. auto-attach clipboard image when paste text is empty            │
│       2. >5 lines → write to file, insert "[Pasted text #N: …]" token   │
│   Ctrl-V / Alt-V        : prompt_toolkit kb → save_clipboard_image       │
│   Right-click → Paste   : context_menu.paste_into_input (app._clipboard) │
└──────────────────────────────────────────────────────────────────────────┘
```

Two distinct image surfaces share a confusingly similar name (`ImageBar` vs
`InlineImageBar`) and live on opposite sides of the conversation (input
attachments vs output thumbnails). This naming is the root cause of several
finding clusters below.

---

## 1. ImageBar (input attachments) — `widgets/status_bar.py:1115`

### 1.1 UX gaps  — HIGH

| ID | Finding | Why it hurts | Fix |
|----|---------|--------------|-----|
| **IB-UX-1** | No per-item remove. `clear_attached_images` only clears all (Esc on empty input via keys.py service). User who attached 3 images by mistake must clear all + redo. | Common workflow: attach screenshot, drag a second screenshot, realise the first was wrong. No way to drop just the first. | Per-thumbnail click action + index-keyed remove. See **SPEC-IB-INTERACTIVE**. |
| **IB-UX-2** | Display is plain text "📎 a.png, b.png" — no thumbnail, no count chip, no size, no dimension. | Users who paste a clipboard screenshot get a generic "📎 clip_20260509_120000_3.png" with no preview to confirm the right thing was attached. | Reuse halfblock thumbnail strip from `InlineImageBar`. See **SPEC-IB-VISUAL**. |
| **IB-UX-3** | When terminal is short (`h < 10`) the bar is hidden, but **the images stay attached**. No indicator anywhere that hidden attachments exist. | Quiet desync between intent and effective payload. User sends with stale screenshot they thought they cleared. | Show a `📎N` chip in StatusBar/HintBar when ImageBar is hidden but `attached_images` non-empty. See **SPEC-IB-VISIBILITY**. |
| **IB-UX-4** | Filenames not truncated. Long auto-generated paste names + 4 attachments overflow horizontally on narrow terminals. | Bar becomes unreadable; potential DOM / wrap issues since `height: auto` is set without `overflow-x`. | Apply `_truncate(name, 24)` + `+N more` overflow tail (already proven in SourcesBar / banner BT-1). See **SPEC-IB-VISUAL**. |
| **IB-UX-5** | One-shot shimmer fires on **add** but not on **clear** or **per-item remove**. Asymmetric feedback. | Removing an image is silent; user is unsure the action took effect. | Symmetric "fade out" or 1-tick highlight on clear. See **SPEC-IB-VISUAL**. |
| **IB-UX-6** | No `aria`-style status announcement. Screen readers won't catch "📎 attached" — the shimmer is the entire signal. | Accessibility regression. | Hint flash already exists in `handle_file_drop_inner` ("attached N images") — keep it; just stop suppressing it when `attached_images` watcher silently no-ops. |

### 1.2 Implementation issues  — MED

| ID | Finding | Detail |
|----|---------|--------|
| **IB-IMPL-1** | Visibility toggling is split across two mechanisms. `update_images` flips `self.display = True/False`, but `services/watchers.on_size` (h<10) flips `image_bar.styles.display = "none"/"block"` and inspects `_static_content` (a private attr) to decide whether to re-show. | The two paths can race on resize — narrow→wide while images attached works, but narrow→wide while images empty leaves `display=block` from the first branch even though there's nothing to show. Centralise in one method `ImageBar.recompute_visibility()`. |
| **IB-IMPL-2** | `_shimmer_once` fires even when `update_images` is called with the same image list as last time (e.g. resize triggers reactive watcher with identity-equal list). | `attached_images` reactive list isn't deduped on identity. Either dedupe in watcher (`if value == self._last_imgs: return`) or guard `_shimmer_once` against running when text equals current `_static_content`. |
| **IB-IMPL-3** | `render()` calls `self.app.get_css_variables()` per repaint when shimmer is active (15 fps × 15 ticks = 225 lookups per attach). | Cache `_sdim` / `_speak` once at the start of `_shimmer_once` — the gradient stops do not change inside a shimmer pass. |
| **IB-IMPL-4** | `_shimmer_skip` is initialised but never populated (always `[]`). Dead state. | Either remove it or use it (e.g. skip the leading "📎 " glyph). |
| **IB-IMPL-5** | `update_images` sets `self.display = True` but the CSS already has `display: none`, requiring a class toggle pattern (used by `InlineImageBar.--visible`). Inconsistent with sibling widget. | Adopt `--visible` class pattern uniformly across both image bars (see SPEC-IB-VISIBILITY). |

### 1.3 Design  — LOW

- **IB-DSGN-1** — `ImageBar` lives in `status_bar.py` despite being neither status nor a bar in the StatusBar sense. Move to `widgets/inline_media.py` next to `InlineImageBar` (they should converge).
- **IB-DSGN-2** — No DESIGN.md tokens for the chip text colour, the shimmer dim/peak gradient stops are reused from `spinner-shimmer-*`. Rename & introduce `attachment-chip-fg/bg` so skin authors can theme it independently.

---

## 2. InlineImageBar (output thumbnails) — `widgets/inline_media.py:298`

### 2.1 UX gaps  — HIGH

| ID | Finding | Why it hurts | Fix |
|----|---------|--------------|-----|
| **IIB-UX-1** | Thumbnails accumulate across the whole session. No pruning when conversation is cleared, no max-thumbnail cap, no remove API. Long sessions leak memory + DOM nodes. | After a heavy day with 50 inline images each session, Textual DOM has 50 widgets with cached `_strips` (each up to 60 cells × 6 rows of `Strip`). | LRU cap (e.g. 40 thumbs) + `clear()` API + hook into `clear_conversation`. See **SPEC-IIB-LIFECYCLE**. |
| **IIB-UX-2** | No deduplication — same image arriving twice (tool re-mount on resize, retry, replay) creates two thumbnails. | Confusing duplicates after retries. | Dedupe on `(realpath, mtime)` key. See **SPEC-IIB-LIFECYCLE**. |
| **IIB-UX-3** | Tooltip is a generic "Click to scroll to image" — not the file path or the source URL. | Users who attach 5 screenshots can't tell which is which from the tooltip. | Tooltip = relative-cwd path, falls back to absolute. See **SPEC-IIB-LIFECYCLE**. |
| **IIB-UX-4** | No keyboard navigation between thumbnails. Mouse-only. | Inaccessible from keyboard-only flows. | Tabbable thumbnails + Enter to scroll-into-view. See **SPEC-IIB-A11Y**. |
| **IIB-UX-5** | When the bar is empty no `--visible` class is removed (currently the class is only added in `add_image` and never removed). The `display: none` default keeps it hidden but if any test or future code mounts a thumbnail then removes it, the bar stays visible empty. | Latent visual regression risk. | Add `_recompute_visibility` after each mount/remove. |

### 2.2 Implementation issues  — MED

| ID | Finding | Detail |
|----|---------|--------|
| **IIB-IMPL-1** | `add_image` uses `idx = len(self._paths)` **after** append. Indexes stay 1-based monotonic; if remove is added later, indexes will drift. | Use a separate stable id, not list length. |
| **IIB-IMPL-2** | `InlineThumbnail._load_strips` is `@work(thread=True)` but `compose()` of `InlineImageBar` only yields a `Horizontal()`. Each `add_image` mounts a thumbnail synchronously then the worker fires; if 5 images mount in a burst, 5 simultaneous PIL decode threads run. | Cap concurrency (semaphore / queue) — `_get_renderer()` for `InlineImage` already does this (`LARGE_IMAGE_BYTES`). Re-use a shared decoder pool. |
| **IIB-IMPL-3** | `InlineThumbnail.on_click` posts `InlineImageBar.ThumbnailClicked` via `post_message`, but the handler `on_inline_image_bar_thumbnail_clicked` walks `self.query(InlineImage)` and matches on `_src_path`. If the user has scrolled past an old `InlineImage` that was unmounted (e.g. ToolBlock collapsed), no match, silent no-op. | Add an explicit "image not currently visible — scroll to top of conversation?" hint, or store a back-reference. |
| **IIB-IMPL-4** | `border-top: solid $panel-lighten-1` always renders the 1-row border even when bar is hidden. Hidden via `display: none` so paint-cost zero, but token may be missing from some skins → renders as default white. | Sweep DESIGN.md to ensure `panel-lighten-1` is set in every bundled skin. |

### 2.3 Design  — LOW

- **IIB-DSGN-1** — No DENSITY axis: bar is 7 rows tall always. In compact mode the whole bottom chrome becomes top-heavy.
- **IIB-DSGN-2** — Thumbnails always halfblock; no kitty graphics protocol path. Inconsistent with `InlineImage` which prefers TGP.

---

## 3. Copy path — `services/theme.py:322`, `osc52.py`, `clipboard_cache.py`

### 3.1 Behaviour bugs  — HIGH

| ID | Finding | Detail / Fix |
|----|---------|--------------|
| **CP-BHV-1** | `copy_text_with_hint` flashes `"⎘  {len(text)} chars copied"` **unconditionally**, even when OSC 52 truncated the payload, even when xclip subprocess failed (the failure is logged at `WARNING` and `set_status_error` is fired, so the user gets two contradictory hints). | Compute success per-channel; flash should reflect actual outcome. If truncated, show `"⎘  N/M chars copied (truncated)"`. See **SPEC-CP-FEEDBACK**. |
| **CP-BHV-2** | `osc52.write` truncates at 50 KB silently (only logs WARNING). User has no idea their 80 KB code block clip was cut to 50 KB until they paste somewhere and find it short. | Bubble truncation outcome up to caller; surface in flash. |
| **CP-BHV-3** | OSC 52 sequence emitted via `os.write(stdout.fileno(), …)` from arbitrary Textual handlers. The doc claims "must only be called from the Textual event loop thread" but `copy_text_with_hint` is called from `@work(thread=True)` paths in some menu actions (the comment lies). | Assert thread, or post via `app.call_from_thread`. |

### 3.2 Implementation issues  — MED

| ID | Finding | Detail |
|----|---------|--------|
| **CP-IMPL-1** | `copy_text_with_hint` belt-and-suspenders runs **all three** paths (OSC52 + Textual `copy_to_clipboard` + xclip) on every call. On Wayland/X11 with no SSH, xclip is the right path; OSC 52 just wastes a stdout write. | Detect terminal capability once (cached); skip OSC 52 when the user is on a local non-tmux session and has xclip available, OR drop xclip when OSC 52 is known to work (kitty/WezTerm/Ghostty/iTerm2 etc.). |
| **CP-IMPL-2** | Truncation re-encodes through UTF-8 to handle multi-byte boundary, but that loop allocates a new bytes object even when truncation didn't happen. Hot path — copy fires on every Ctrl-C / context menu. | Guard the re-encode block behind `if len(raw) > _MAX_RAW_BYTES`. (Already partially guarded — verify it's a strict early-return.) |
| **CP-IMPL-3** | `clipboard_cache.write_html` uses unix-time-seconds filename — if user fires two HTML copies in the same second, second overwrites first. | Add `_<counter>` suffix or use `time.time_ns()`. |
| **CP-IMPL-4** | `clipboard_cache.prune_expired` iterates entire cache dir; no upper file count cap. | Add hard cap of e.g. 200 entries (LRU prune). |

### 3.3 Design  — LOW

- **CP-DSGN-1** — `copy_text_with_hint` always copies via `app._clipboard = text` (an internal field on Textual App) — but `paste_into_input` reads `app.clipboard` (different attribute). Mismatch between in-process clipboard set/get, surfaces as "right-click → Paste" inserting stale text. Investigate.
- **CP-DSGN-2** — No "copy as link" / "copy as file path" affordance for paths — `context_menu.copy_path_action` exists for tool blocks but not for general selected text.

---

## 4. Paste path — `input/widget._on_paste`, `app.on_paste`, `cli.py` bracketed-paste

### 4.1 Behaviour bugs  — HIGH

| ID | Finding | Detail / Fix |
|----|---------|--------------|
| **PS-BHV-1** | `cli.py` bracketed-paste handler calls `_try_attach_clipboard_image()` synchronously when pasted text is empty. On WSL/Windows that runs `powershell.exe -Command "…"` with **15 s timeout**. Prompt-toolkit event loop blocks for the entire duration. | Run on a worker thread; show "⏳ checking clipboard for image…" hint; attach when worker resolves. See **SPEC-PS-NONBLOCKING**. |
| **PS-BHV-2** | `_should_auto_attach_clipboard_image_on_paste` returns True only when text is empty. **But** if the user has `Ctrl+V` mapped by the terminal (macOS, iTerm2), the image-only paste path comes through bracketed paste with empty text + image data on the system clipboard — same as Windows. So far so good. The bug: on Linux GNOME Terminal where Ctrl+V is **not** intercepted by terminal, `c-v` keybinding fires `_try_attach_clipboard_image` even when there's text on the clipboard, **silently dropping the text paste**. | Check `has_clipboard_image()` first; fall through to text paste otherwise. |
| **PS-BHV-3** | `HermesInput._on_paste` fires `_flash_hint` for >80-char pastes but `app.on_paste` (other widgets focused) does not. Inconsistent feedback. | Centralise paste-feedback logic in one place (`feedback.flash_paste(N)`). |

### 4.2 Implementation issues  — MED

| ID | Finding | Detail |
|----|---------|--------|
| **PS-IMPL-1** | `parse_dragged_file_paste` triggers `path.exists()` for every token. With `_MAX_FILE_DROP_LINES=10`, a malicious paste of 10 paths each 4 KB slow-stat over NFS could block the event loop. | Run on worker; or hard-cap path length. |
| **PS-IMPL-2** | Path detection logic is duplicated three times: `HermesInput._on_paste` (Paste event), `HermesInput.on_text_area_changed` (post-mutation diff), `HermesInput._on_key` enter (raw text). Each branch has subtly different rules (single-line bias, quote stripping). | Extract single resolver `_resolve_dropped_paths(text) -> list[Path] | None`. |
| **PS-IMPL-3** | `replace_flat` in `HermesInput` replaces from flat offset by walking lines twice — O(n²) for long buffers. Fired for every drop. | Use `text[:start]`, `text[end:]` split + `load_text(new)`; or store a precomputed line-offset table. |
| **PS-IMPL-4** | `parse_dragged_file_paste` "single-line with spaces" recovery (l.211-214) only triggers when the **first** token doesn't exist; if a multi-line paste contains one missing path among valid ones, the entire paste is rejected (returns None). UX-wise: paste 5 paths, one moved → all 5 lost. | Partial-success: return the valid paths + push remainder back as text. |

### 4.3 Design  — LOW

- **PS-DSGN-1** — Three paste entrypoints (`HermesInput._on_paste`, `app.on_paste`, prompt_toolkit bracketed-paste) implement subtly different policies. Document the matrix. The new Textual TUI input should not still rely on prompt_toolkit code paths after migration completes.
- **PS-DSGN-2** — Right-click → Paste reads `app.clipboard` (Textual built-in); HermesInput paste uses `event.text`. There's no path that reads the **OS clipboard** from a Paste menu action — `app.clipboard` only has whatever Textual set internally. Right-click → Paste pastes nothing on a fresh start. Confirmed by inspection of `context_menu.paste_into_input` — it reads `app.clipboard`, not OS clipboard. **HIGH** if confirmed: right-click paste broken for OS-set clipboard.

---

## 5. Drag-and-drop — `file_drop.py`, `services/watchers.handle_file_drop`

### 5.1 Behaviour gaps  — MED

| ID | Finding | Detail / Fix |
|----|---------|--------------|
| **DD-BHV-1** | `classify_dropped_file` returns `kind="directory"` and the directory path is inserted as a **link token**, but a directory dropped onto an LLM is rarely useful. No flag, no expansion, no warning. | Either: (a) refuse directories with a hint "drop a file, not a folder"; or (b) expand into a glob preview "drop a folder is treated as `dir/**/*`?". |
| **DD-BHV-2** | `unsupported_binary` is rejected silently with an unspecific reason. The current hint `"⚠ dropped 1 unsupported items"` doesn't tell the user **which** file was rejected. | Include first rejected filename in hint; expose all in tool-tip / log. |
| **DD-BHV-3** | `IMAGE_EXTENSIONS` excludes `.heic` / `.heif` / `.avif`. Users on iOS-export pipelines drop these constantly. | Add `.heic`, `.heif`, `.avif`. |
| **DD-BHV-4** | `format_link_token` returns the path quoted with `"` if it contains spaces. Already double-quoted strings re-quote as `""path""`. Tokens with embedded quotes break. | Use `shlex.quote`. |
| **DD-BHV-5** | `detect_file_drop_text` greedy-prefix recovery (l.266-280) is O(n × paths-checked) where each check is a stat syscall. A 2 KB paste produces ~250 stat probes against `/`. | Bound to first-N-spaces and document the upper bound. |

### 5.2 UX gaps  — MED

| ID | Finding | Fix |
|----|---------|-----|
| **DD-UX-1** | Drop hint `"linked 3 files · attached 1 image"` is one line in the HintBar; it disappears in 1.2s. No persistent ledger. | Persist last-drop result for 8 s minimum or until next user keystroke. |
| **DD-UX-2** | If drop fires while a modal interrupt is active, hint says "file drop unavailable while prompt is open" — but doesn't queue the paths. User has to redo the drag after dismissing the modal. | Buffer paths and replay on `interrupt_state == None`. |
| **DD-UX-3** | No undo. If a drop replaces selected text in the input with a path token, Ctrl-Z doesn't restore. | Add to input undo stack. |

---

## 6. Cross-cutting — Convergence opportunities

| ID | Theme | Recommendation |
|----|-------|----------------|
| **X-1** | `ImageBar` and `InlineImageBar` should be consolidated under one module + share the halfblock thumbnail strip widget. Distinguish via a `direction` prop (`outgoing` for input attachments, `inbound` for agent output). | See **SPEC-X-CONSOLIDATE**. |
| **X-2** | Three paste paths exist (Textual input, Textual non-input, prompt_toolkit). After Textual migration completes, retire prompt_toolkit paths or move their unique features (5+ line collapse to file) into the Textual path. | See **SPEC-X-PASTE-UNIFY**. |
| **X-3** | Clipboard image extraction is tested but its `has_clipboard_image()` capability check runs synchronously off the event loop. Build a small `ClipboardService` that owns capability detection + image extraction off-thread. | See **SPEC-X-CLIPBOARD-SERVICE**. |
| **X-4** | Define a single `attachment-chip-fg/bg/shimmer-dim/shimmer-peak` token block in DESIGN.md, used by both bars and the StatusBar overflow chip. | See **SPEC-X-DESIGN-TOKENS**. |

---

## 7. Severity summary

| Severity | Count | Where the cost lands |
|----------|-------|----------------------|
| **HIGH** | 11    | IB-UX-1..3, IIB-UX-1..3, CP-BHV-1..3, PS-BHV-1..3, PS-DSGN-2 (right-click paste) |
| **MED**  | 21    | IB-IMPL/UX-4..5, IIB-IMPL/UX-4..5, CP-IMPL/DSGN, PS-IMPL/DSGN, DD-* |
| **LOW**  | 7     | IB-DSGN-1..2, IIB-DSGN-1..2, CP-DSGN-2, PS-DSGN-1, DD-misc |

---

## 8. Spec drafts (one per file under `/home/xush/.hermes/`)

The following specs are drafted below; each is a self-contained slice ready to
move to its own file and enter the iterate-review loop.

1. **SPEC-IB-INTERACTIVE** — ImageBar per-item remove + click + keyboard nav (IB-UX-1, IB-UX-5)
2. **SPEC-IB-VISUAL** — ImageBar thumbnails + truncation + count chip (IB-UX-2, IB-UX-4)
3. **SPEC-IB-VISIBILITY** — ImageBar visibility resolver + "hidden but attached" indicator (IB-UX-3, IB-IMPL-1, IB-IMPL-5)
4. **SPEC-IIB-LIFECYCLE** — InlineImageBar LRU cap + dedupe + clear hook + path tooltip (IIB-UX-1..3, IIB-UX-5)
5. **SPEC-IIB-A11Y** — InlineImageBar keyboard navigation + density (IIB-UX-4, IIB-DSGN-1)
6. **SPEC-CP-FEEDBACK** — Copy hint truthful outcome + truncation surface (CP-BHV-1..2)
7. **SPEC-CP-CHANNELS** — Per-terminal capability resolver for OSC52/xclip/Textual (CP-IMPL-1)
8. **SPEC-PS-NONBLOCKING** — Off-thread clipboard image extraction (PS-BHV-1)
9. **SPEC-PS-UNIFY** — Single `_resolve_dropped_paths` resolver + right-click OS-clipboard paste (PS-IMPL-2, PS-DSGN-2)
10. **SPEC-DD-POLICY** — Drop policy: directory handling, HEIC/AVIF, named rejections, queue-during-modal, undo (DD-BHV-1..4, DD-UX-1..3)
11. **SPEC-X-CONSOLIDATE** — Merge ImageBar + InlineImageBar under shared module/widget (X-1)
12. **SPEC-X-DESIGN-TOKENS** — Add attachment-chip skin tokens (IB-DSGN-2, X-4)

Each draft below contains: status header, frame (concept/file paths), acceptance criteria, file changes, test list, risks, implementation order. Ready for the spec review loop.

---

# SPEC-IB-INTERACTIVE — ImageBar per-item interaction

**Status:** DRAFT
**Owner-paths:** `widgets/inline_media.py` (post-consolidation) or `widgets/status_bar.py` (current), `services/watchers.py`, `services/keys.py`
**Concept doc:** none (input attachment surface — under composer-concept.md scope)

## Frame
Treat each attached image as an **interactive chip**: click to inspect, ✕ to remove. Keyboard reachable.

## Acceptance
1. Each attachment renders as a chip with: leading `📎`, truncated filename (≤24 chars), trailing `✕` button hot-zone.
2. Click on chip body → toast with full filename + size.
3. Click on ✕ → remove that one image from `attached_images`. Remaining images re-index. HintBar flashes `"detached <name>"`.
4. Tab into ImageBar reaches first chip; Left/Right cycles, Backspace/Delete on focused chip removes it.
5. Esc on focused chip returns focus to `#input-area`.
6. Symmetric shimmer (or 1-tick fade) on remove.

## File changes
- `widgets/inline_media.py`: new `AttachmentChip` widget (Static-based, focusable, has `_path`, `_index`, on_click→`Removed` message, BINDINGS for delete/escape).
- `widgets/inline_media.py`: refactor `ImageBar.update_images` to mount/unmount chips instead of rebuilding `Text`.
- `services/watchers.py`: `on_image_chip_removed(event)` — remove from `attached_images` reactive.
- BINDINGS at app level — add `delete` to attachment chips; ensure no collision with existing.

## Tests
- `test_image_bar_chip_remove` — attach 3, remove middle, list now [0, 2].
- `test_image_bar_keyboard_nav` — tab to first chip, right arrow advances.
- `test_image_bar_remove_emits_hint` — feedback.flash called with key `attachment-detach`.
- `test_image_bar_chip_truncation` — 40-char filename truncated to "…".
- `test_image_bar_focus_return_on_escape` — escape on chip refocuses input-area.

## Risks
- Tab focus conflict with HermesInput suggestion overlay — gate chip focus to `attached_images != []`.
- Click hit-zone for ✕ in a 1-row Static — need explicit width target (≥3 cells).

## Implementation order
1. AttachmentChip widget + tests in isolation.
2. ImageBar refactor to mount chips + dedupe shimmer with chip-add animation.
3. Watchers wiring + keys binding.
4. Hint integration + feedback channel test.

---

# SPEC-IB-VISUAL — ImageBar thumbnails + truncation + count chip

**Status:** DRAFT
**Owner-paths:** `widgets/inline_media.py`, `cli/skins/*.md` for new tokens

## Frame
Promote attachments from text label to visual chips: optional inline halfblock thumbnail, truncated name, size suffix.

## Acceptance
1. When `display.image_bar_thumbnails: true` (new flag, default true), each chip embeds a 6-col × 3-row halfblock thumbnail to the left of the name.
2. Chip width budget: `min(40, terminal_width / max_chips)`. When budget exceeded, drop thumbnail first, then truncate name to 12 chars, then collapse to count chip `[+N more]`.
3. Size suffix `(123 KB)` appended when chip width allows.
4. Bar height clamps to `7` when thumbnails enabled, `1` otherwise.
5. New skin tokens `attachment-chip-fg`, `attachment-chip-bg`, used from DEFAULT_CSS.

## File changes
- `widgets/inline_media.py`: shared `_render_thumb_strip(path, cols, rows)` helper, used by InlineThumbnail and AttachmentChip alike.
- `config.py`: `display.image_bar_thumbnails: True` flag.
- `skins/*.md`: add `attachment-chip-fg/bg` to all 11 bundled skins (default to `$accent`/`$panel`).

## Tests
- `test_image_bar_thumb_render` — chip with thumb has 6+name strips.
- `test_image_bar_thumb_disabled_via_flag` — flag false → 1-row chip.
- `test_image_bar_overflow_collapses_to_count_chip` — 8 attachments on 80-col → 5 chips + `+3 more`.
- `test_image_bar_size_suffix` — small file shows "(N KB)"; <1 KB or unknown omits.

## Risks
- Thumbnail decode on every attach can stall the event loop for large images. Reuse `_load_strips` worker pattern.
- Skin churn — must update every bundled DESIGN.md.

---

# SPEC-IB-VISIBILITY — ImageBar visibility resolver

**Status:** DRAFT
**Owner-paths:** `widgets/inline_media.py`, `services/watchers.py`, `widgets/status_bar.py` (StatusBar chip)

## Frame
Single resolver `recompute_visibility(height, attached_count)` returns one of: `hidden`, `visible`, `compact-hidden-with-indicator`. Both image bars adopt the same `--visible` class pattern.

## Acceptance
1. `ImageBar.recompute_visibility()` is the only writer to `display`. Both `update_images` and `on_size` route through it.
2. When `attached_count > 0` and `terminal_height < 10`, ImageBar is hidden; StatusBar shows a `📎N` chip in its right segment.
3. When `terminal_height >= 10` again, the chip disappears and the bar reappears.
4. `--visible` class pattern adopted: ImageBar uses class toggle, not direct `display`.
5. `InlineImageBar.add_image` no longer adds `--visible` if `_paths` is empty post-add (defensive).

## File changes
- `widgets/inline_media.py`: `recompute_visibility` method.
- `services/watchers.py`: `on_size` and `on_attached_images` route through `recompute_visibility`.
- `widgets/status_bar.py`: StatusBar reactive `attachment_count_when_hidden`, render chip when nonzero.

## Tests
- `test_image_bar_visibility_resolver_table` — 4×2 table (h<10 / h≥10) × (count==0 / count>0).
- `test_status_bar_attachment_chip_appears_when_image_bar_hidden`.
- `test_image_bar_visibility_no_race_on_resize_storm` — 100 resize events do not leave ImageBar in `display=block` while empty.

---

# SPEC-IIB-LIFECYCLE — InlineImageBar lifecycle hardening

**Status:** DRAFT
**Owner-paths:** `widgets/inline_media.py`, `app.py` `on_image_mounted`, lifecycle hooks

## Frame
The bar is a per-conversation accumulator. It should: cap at a configurable maximum, dedupe on path, expose `clear()`, and expose tooltips that identify the file.

## Acceptance
1. Hard cap `_MAX_THUMBNAILS = 40`. When exceeded, oldest pruned (LRU); a `+M older` count chip is added.
2. `add_image(path)` becomes idempotent on `(realpath, mtime)` — re-mount of same image reuses the existing thumbnail (highlight pulse only).
3. `clear()` API removes all thumbnails and resets `_paths`. Wired into `clear_conversation` lifecycle hook.
4. Tooltip per thumbnail = relative-cwd path; absolute when not under cwd.
5. After click → scroll, target `InlineImage` flashes 1-tick highlight if found, otherwise hint flash `"image no longer in view"`.

## File changes
- `widgets/inline_media.py`: `_MAX_THUMBNAILS`, `_paths_by_key` dict, `clear()` method, dedupe key.
- `app.py`: register `on_clear_conversation` hook → `InlineImageBar.clear`.
- `widgets/inline_media.py`: `_OldnessChip` mini widget for `+M older`.

## Tests
- `test_inline_image_bar_lru_cap` — mount 50 → 40 thumbnails + 1 oldness chip.
- `test_inline_image_bar_dedupe_on_path` — same path twice → 1 thumbnail.
- `test_inline_image_bar_clear_on_conversation_clear`.
- `test_inline_image_bar_tooltip_relative_path`.
- `test_inline_image_bar_click_no_match_flashes_hint`.

---

# SPEC-IIB-A11Y — Keyboard navigation + density

**Status:** DRAFT
**Owner-paths:** `widgets/inline_media.py`

## Frame
Add a `--compact` density (height: 4) and tab-reachable thumbnails with Enter to scroll-to-image.

## Acceptance
1. `InlineThumbnail` is `can_focus = True`. Tab order: end of bar reachable from output panel.
2. Enter on focused thumbnail = same effect as click.
3. `[` / `]` cycles to prev/next thumbnail.
4. `--compact` class set when app is in compact density: thumb 8×4 instead of 10×6, bar height 5 instead of 7.

## Tests
- `test_inline_thumbnail_focusable_and_enter_scrolls`.
- `test_inline_thumbnail_bracket_keys_cycle`.
- `test_inline_image_bar_compact_density_dimensions`.

---

# SPEC-CP-FEEDBACK — Truthful copy outcome

**Status:** DRAFT
**Owner-paths:** `services/theme.py`, `osc52.py`

## Frame
Every copy returns a `CopyResult(channel_used, bytes_copied, truncated_from)` and the flash text is built from it.

## Acceptance
1. `osc52.write` returns `CopyResult` not `bool`. Caller composes flash.
2. Flash text:
   - success, no truncation → `"⎘  N chars copied"`
   - truncated → `"⎘  N/M chars copied (truncated to terminal cap)"`
   - all channels failed → `"⚠ copy failed — see log"` (no positive flash).
3. `set_status_error` no longer fires from xclip-failure when OSC52 succeeded; it fires only when **every** channel failed.
4. `_log.warning` instead of `_log.debug` for OSC52 truncation (already present) — keep, but additionally the user-visible flash conveys it.

## Tests
- `test_copy_truncated_flash_includes_truncation_marker`.
- `test_copy_all_channels_failed_no_positive_flash`.
- `test_copy_osc52_succeeds_xclip_fails_flash_says_copied`.

---

# SPEC-CP-CHANNELS — Capability-resolved copy channel

**Status:** DRAFT
**Owner-paths:** `services/theme.py`, new `tui/clipboard_caps.py`

## Frame
Detect terminal capability once per process; route copy to the most reliable single channel; fall back ladder only when primary fails.

## Acceptance
1. `clipboard_caps.detect()` returns one of `osc52`, `system_pyperclip`, `xclip`, `wl-copy`, `none`. Cached per-process.
2. `copy_text_with_hint` chooses primary; on `CopyResult.success=False`, descends ladder.
3. SSH/tmux always picks `osc52` first regardless of local clipboard tools.
4. Probe writes `\x1b]52;c;?\x07` on terminals with known query support? — out of scope; cap is heuristic-only (env vars: `TERM`, `KITTY_WINDOW_ID`, `WT_SESSION`, `SSH_CONNECTION`).

## Tests
- `test_caps_detect_kitty_picks_osc52`.
- `test_caps_detect_ssh_picks_osc52`.
- `test_caps_detect_local_x11_picks_xclip`.
- `test_copy_falls_back_when_primary_fails`.

---

# SPEC-PS-NONBLOCKING — Off-thread clipboard image extraction

**Status:** DRAFT
**Owner-paths:** `cli.py` paste/Ctrl-V handlers, `clipboard.py`, `services/clipboard.py` (new)

## Frame
Clipboard subprocess runs (PowerShell/wl-paste/xclip/osascript) **always** off the event/PT loop, with a non-blocking "checking clipboard…" feedback marker.

## Acceptance
1. `_try_attach_clipboard_image` returns immediately; runs `save_clipboard_image` on a worker; on completion posts an `AttachmentResolved` event.
2. While in flight, HintBar flashes `"⏳ checking clipboard…"` (key `clipboard-probe`).
3. Resolved → flash `"📎 attached from clipboard"`; failed → `"clipboard had no image"`.
4. New `services/clipboard.py` ClipboardService with: `probe(callback)`, `extract(dest, callback)`, `cancel_in_flight()`. Used by both Textual TUI and prompt_toolkit shim.
5. Hard timeout 8 s; on timeout flash `"clipboard probe timed out"`.

## Tests
- `test_clipboard_service_probe_off_thread`.
- `test_clipboard_service_extract_callback_fired_on_event_loop`.
- `test_clipboard_service_timeout_emits_hint`.
- `test_paste_handler_returns_within_50ms_with_pending_marker`.

---

# SPEC-PS-UNIFY — Single resolver + OS clipboard right-click paste

**Status:** DRAFT
**Owner-paths:** `input/widget.py`, `app.py`, `services/context_menu.py`

## Frame
One `_resolve_dropped_paths(text)` lives in `file_drop.py`. All three paste entrypoints call it. Right-click paste reads from OS clipboard (via ClipboardService), not `app.clipboard`.

## Acceptance
1. New `file_drop.resolve_dropped_paths(text, *, multi_line: bool = True) -> list[Path] | None` consolidates `parse_dragged_file_paste` + `detect_file_drop_text` + `on_text_area_changed` heuristics.
2. `HermesInput._on_paste`, `app.on_paste`, `cli.py` bracketed-paste (where applicable) all call this single function.
3. `context_menu.paste_into_input` reads OS clipboard via ClipboardService when `app.clipboard` is empty.
4. `_resolve_dropped_paths` returns partial-success: a list of `Path` plus a `remainder_text` string for any unrecognised tail; the watcher inserts both.

## Tests
- `test_resolve_dropped_paths_three_call_sites_agree` — same input across all three.
- `test_paste_partial_success_inserts_remainder`.
- `test_right_click_paste_reads_os_clipboard_when_app_clipboard_empty`.

---

# SPEC-DD-POLICY — Drag-and-drop policy refinements

**Status:** DRAFT
**Owner-paths:** `file_drop.py`, `services/watchers.py`

## Frame
Spell out drop policy for directories, unsupported binaries, modal queueing, undo.

## Acceptance
1. Directories: rejected by default with hint `"drop a file, not a folder (use /index <dir>)"`. Configurable via `display.drop_directory_as_glob: false` to expand to `dir/**/*`.
2. Unsupported binaries: hint includes first rejected filename: `"⚠ skipped <name> (unsupported)"`.
3. `IMAGE_EXTENSIONS` updated: `+.heic +.heif +.avif`.
4. `format_link_token`: switch to `shlex.quote`.
5. `detect_file_drop_text` greedy-prefix: bound to first 12 spaces; document.
6. Drop while modal open: paths buffered into `_pending_drop_queue`, replayed when `interrupt_state == None`. Hint `"queued N paths — will attach after prompt closes"`.
7. Drop into HermesInput pushes a single undo entry that, when undone, restores prior input value AND removes any image just attached to `attached_images`.

## Tests
- `test_drop_directory_default_rejected`.
- `test_drop_directory_glob_when_configured`.
- `test_drop_unsupported_binary_hint_includes_filename`.
- `test_format_link_token_shlex_quoted`.
- `test_drop_during_modal_buffered_and_replayed`.
- `test_drop_undo_restores_input_and_removes_image`.

---

# SPEC-X-CONSOLIDATE — Merge ImageBar + InlineImageBar

**Status:** DRAFT
**Owner-paths:** `widgets/inline_media.py`, deletion in `widgets/status_bar.py`, `app.py` compose order

## Frame
One module, one widget class with a `direction` prop (`outgoing` for input attachments, `inbound` for agent output). Shared chip rendering, shared LRU + dedupe.

## Acceptance
1. `widgets/inline_media.py` exposes one class `AttachmentBar` with `direction: Literal["outgoing", "inbound"]`.
2. Outgoing variant carries the input attachment behaviour (per-item remove, hint flash, count chip).
3. Inbound variant carries the inline-thumb scroll-to-image behaviour.
4. Both share: the same `AttachmentChip` widget, the LRU cap, the dedupe key, the `--visible` class pattern.
5. `widgets/status_bar.py:ImageBar` removed; `app.py` composes two `AttachmentBar` instances.
6. `widgets/__init__.py` re-exports preserved as backwards-compat shims (`ImageBar = AttachmentBar.outgoing_subclass(); InlineImageBar = …`).

## Tests
- `test_attachment_bar_outgoing_behaviour_unchanged_vs_imagebar`.
- `test_attachment_bar_inbound_behaviour_unchanged_vs_inlineimagebar`.
- `test_attachment_bar_shared_visibility_resolver`.
- `test_app_composes_two_attachment_bars`.

## Risks
- Test surface across both bars touches ~30 existing tests; rename + re-import sweep.
- Backwards-compat shims must keep pre-existing memory entries valid.

## Implementation order
- After SPEC-IB-* and SPEC-IIB-* land. This is the convergence step.

---

# SPEC-X-DESIGN-TOKENS — Attachment skin tokens

**Status:** DRAFT
**Owner-paths:** `skins/*.md` (all 11), `widgets/inline_media.py`

## Frame
Centralise attachment colours into named tokens.

## Acceptance
1. New tokens: `attachment-chip-fg`, `attachment-chip-bg`, `attachment-chip-shimmer-dim`, `attachment-chip-shimmer-peak`, `attachment-chip-remove-fg`.
2. All bundled skins set sensible defaults (default → `$accent`, `$panel`, current shimmer stops, `$error`).
3. `widgets/inline_media.py` DEFAULT_CSS uses these tokens; no literal hex.
4. CSS-1 lint gate updated to include the new keys (existing skin var diagnostics).

## Tests
- `test_design_tokens_present_in_all_bundled_skins` — for each skin, all 5 tokens parse from DESIGN.md.
- `test_attachment_chip_falls_back_to_accent_on_token_missing`.

---

## Implementation order across all specs

```
Phase 1 (independent groundwork)
  SPEC-X-DESIGN-TOKENS              (skins setup)
  SPEC-CP-FEEDBACK                  (CopyResult plumbing)
  SPEC-DD-POLICY                    (file_drop.py refinements)
  SPEC-IIB-LIFECYCLE                (LRU + dedupe + clear)

Phase 2 (depend on phase 1)
  SPEC-IB-VISIBILITY                (single resolver)
  SPEC-IB-VISUAL                    (uses tokens from X-DESIGN-TOKENS)
  SPEC-IB-INTERACTIVE               (per-item remove)
  SPEC-IIB-A11Y                     (keyboard nav)
  SPEC-CP-CHANNELS                  (capability resolver)
  SPEC-PS-NONBLOCKING               (off-thread clipboard)
  SPEC-PS-UNIFY                     (single resolver)

Phase 3 (convergence)
  SPEC-X-CONSOLIDATE                (merge bars)
```
