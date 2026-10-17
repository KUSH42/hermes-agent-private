# Composer Concept: Three Axes, One Input Surface

**Status:** APPROVED
**Version:** 1.8
**Last updated:** 2026-10-13
**Scope:** the prompt-entry surface at the bottom of the OutputPane — chevron, text area, ghost suggestion, legend bar, completion overlay, and the relays that feed it.
**Audience:** anyone touching `hermes_cli/tui/input/`, `widgets/input_legend_bar.py`, `completion_overlay.py`, `completion_list.py`, `completion_context.py`, `path_search.py`, or app-level routing for those (`HermesApp.on_path_search_provider_batch`, `_open_skill_picker`, `_svc_keys.dispatch_input_submitted`).

---

## Why this document exists

The composer is the single channel through which every user intention reaches the harness. Its surfaces have grown organically: an InputMode enum here, a CompletionTrigger dataclass there, a PathSearchProvider relay routed through the app, a ghost-text mixin layered onto a vendored TextArea. The pieces work, but there is no shared frame that names *which axis a feature touches*. Reviewers debate "where does this rule belong?" because the territory is not mapped.

This note declares the frame. It does not propose a rewrite. It names what the code already does so future audits, specs, and reviews share vocabulary.

### Design voice

The composer is a quiet line that tells the user three things at once: **what regime they are in** (typing freely, recalling, locked, shelling), **what they are typing** (a prompt, a command, a path, a skill), and **what the harness will offer back** (a ghost, an overlay, a picker, a flash). Idle, it is one row of dim chrome. Active, it gains a chevron color shift, a single legend row, and at most one floating overlay. The aesthetic target is "search field at rest" not "IDE with palettes": rich when consulted, recedes otherwise. Every channel rule below serves that posture.

---

## The frame at a glance

```
            ┌─────────────────────────────────────────────────────┐
            │           HermesInput axis bus (single instance)     │
            │   ┌────────┐    ┌────────┐    ┌──────────────┐       │
            │   │  MODE  │    │  KIND  │    │    ASSIST    │       │
            │   └───┬────┘    └────┬───┘    └──────┬───────┘       │
            └──────┼──────────────┼────────────────┼───────────────┘
                   │              │                │
    ┌──────────────┼──────────────┼────────────────┼──────────────┐
    │              ▼              ▼                ▼              │
    │      ┌────────────────────────────────────────────────┐     │
    │      │  Channels (visual / glyph / motion / a11y)     │     │
    │      │  chevron · legend · overlay · ghost · placeholder│   │
    │      └────────────────────────────────────────────────┘     │
    │              │              │                │              │
    │              ▼              ▼                ▼              │
    │      ┌──────────────────────────────────────────────┐       │
    │      │  Chevron · TextArea · GhostText · LegendBar  │       │
    │      │            · CompletionOverlay               │       │
    │      └──────────────────────────────────────────────┘       │
    │                       (one composer)                        │
    └─────────────────────────────────────────────────────────────┘
                                │
                   ┌────────────┴────────────┐
                   ▼                         ▼
           PathSearchProvider           Skill picker,
           (app-level relay)            feedback service,
                                        history file I/O
```

Every observable state of the composer is the product of **three orthogonal axes**:

| Axis | Values | Question |
|------|--------|----------|
| **MODE** | `NORMAL, BASH, REV_SEARCH, COMPLETION, LOCKED` (resolver: `_compute_mode()`) | What regime is the composer in? |
| **KIND** | `NONE, NATURAL, SLASH_COMMAND, SLASH_SUBCOMMAND, PATH_REF, PLAIN_PATH_REF, ABSOLUTE_PATH_REF, SKILL_INVOKE` (resolver: `detect_context()`) | What is the user typing? |
| **ASSIST** | `NONE, GHOST, GHOST_BIDIR, OVERLAY, PICKER` persistent (`AssistKind`; single write site `_resolve_assist()`), plus transient `HINT_FLASH, ERROR_FLASH` (feedback channels, not `AssistKind` values) | What is the composer offering back? |

Each axis has a **resolver** (decides the value) and **subscribers** (react to it). MODE is published on `HermesInput._mode` (reactive); KIND lives on `_current_trigger.context` (`CompletionTrigger`, never `None` — initialized to a `NONE`-context trigger); ASSIST persistent state lives on the `HermesInput.assist` reactive (`AssistKind`); transient flashes are feedback-service concerns outside it. Every render decision is a lookup into the (mode, kind, assist) cube. Every part of the composer (chevron, placeholder, legend, ghost, overlay) is a function of those three values, written in shared channels.

> **Note on terminology.** "Mode" already exists in code as `InputMode`; the axis is named to match. "Kind" generalises the existing `CompletionTrigger.context` field — the doc uses **KIND** as the axis name and prints the actual enum values verbatim to keep the indirection thin. "Assist" is a new umbrella for the four ways the composer offers feedback; its persistent values live on the `assist` reactive; flashes stay in the feedback service.

### UX intent per axis

Each axis owns one user-visible question; that ownership is what makes the axes orthogonal.

- **MODE owns regime legibility.** "Am I typing a prompt, recalling history, shelling, or waiting?" The user must know this within one glance, regardless of what they are typing or whether help is offered. Chevron + placeholder carry it.
- **KIND owns intent classification.** "Is this a prompt, a slash command, a path, a skill?" KIND is invisible until the user types a sigil; before that, it sits at `NONE`. The sigils themselves are the primary glyph signal; the overlay is the secondary visual signal.
- **ASSIST owns offered help.** "Is the composer suggesting, listing, picking, flashing, or quiet?" ASSIST is the only axis the *user* does not control directly — the composer decides whether to offer help based on (MODE, KIND, content, history, focus, lock). When MODE and KIND are unambiguous and uncontroversial, ASSIST falls to `NONE` and the composer goes silent.

Axis collisions (e.g. should ERROR_FLASH win over BASH placeholder?) are decided by the channel rules, not by axis precedence — see §Channels.

---

## User view — what you type, see, and press

This section states the composer from the user's side. The axes above explain why; these tables state what. Sources: `_on_key` in `input/widget.py`, `services/keys.py`, `InputLegendBar.LEGEND_ENTRIES`, `completion_list.py`. Every row is from a code reading; none was run in the live app.

### Sigils

The idle placeholder names four sigils: `@file · /cmd · $skill · !shell`. Each starts a different assist.

| You type | Where it works | You see | Accept | Cancel |
|---|---|---|---|---|
| `/cmd` | `/` at column 0, single line | Slash list and a description panel | Tab or Enter | Esc |
| `/cmd sub` | one space after a command | Subcommand list | Tab or Enter | Esc |
| `@path` | at a token start | File list; a shimmer row shows while the search runs | Tab or Enter | Esc |
| `./`, `../`, `~/`, `/abs/path` | at a token start | Same file list | Tab or Enter | Esc |
| `$skill` | `$` at column 0, not in shell mode | Full skill picker (not an inline list) | Enter runs it; Tab pastes it | Esc |
| `!cmd` | `!` plus a word character at column 0 | Chevron `$` and the "shell mode" legend | Enter runs the command | Backspace at column 1 removes the `!`; Ctrl+C clears the line |

`!important` does not start shell mode: the `!` needs a word character after it.

### Empty and waiting states of the completion list

The list shows one of these rows when it has no items (text from `_EMPTY_REASON_TEXT`):

| Reason | Text |
|---|---|
| search running | `searching…` or `loading…` |
| too few characters | `keep typing — 2+ chars to match` |
| no command match | `no command match — /help for list` |
| path missing | `path not found — try @ alone` |
| no results | `no results` |

An auto-close timer then dismisses the overlay (`AutoDismiss`, P0-B). The delay value is not stated here; read `completion_list.py`.

### Keys by state

In the Locked column, only printable keys are verified as ignored (`_on_key` returns early when the composer is disabled). The other Locked cells say "Ignored" by expectation and were not traced. The Esc Locked cell is traced to `services/keys.py` (`browse_mode = False` branch of the Esc handling; browse mode, when no modal, assist overlay or side pane takes Esc first) and to the Esc bindings of `overlays/interrupt.py`, the `undo_state = None` writes in `overlays/_adapters.py` and the `undo_state` block of `services/keys.py` (undo prompt); the other Locked cells stay "Ignored by expectation, not traced". The send-now Locked cell is guaranteed by the `disabled` guard in `_submit` (called by `action_submit_now`) (focus loss is not traced).

| Key | Typing | Overlay open | Ghost showing | Rev-search | Locked |
|---|---|---|---|---|---|
| Enter | Submit. A dropped file path attaches the file instead. While an agent runs, the message is queued (except /steer, which interrupts then queues). | Accept the highlighted item, unless it already equals the typed command; then submit | Submit | Accept the match and submit | Ignored |
| Ctrl+Enter / Ctrl+S | Send now: interrupts a running agent and queues the message | Same as Typing (the highlighted item is not accepted) | Same as Typing | Accept the match, then send now | Ignored |
| Shift+Enter | New line | New line | New line | — | Ignored |
| Tab | Same as → | Accept the highlighted item | Accept the ghost | — | Ignored |
| → | Move cursor | Move cursor | Accept the ghost | — | Ignored |
| ↑ / ↓ | Move through history at the first or last row; otherwise move the cursor | Move the highlight; while browsing history under a slash overlay, move through history | Same as Typing | Previous or next match | Ignored |
| PgUp / PgDn | Default text-area paging | Page the list | Default text-area paging | — | Ignored |
| Esc | Clear an error flash; otherwise pass to the app (cancel an overlay, interrupt a running agent, or enter browse mode) | Close the overlay | Pass to the app | Accept the match | Close the undo prompt or exit browse mode (when no modal, assist overlay or side pane takes Esc first) |
| Ctrl+R | Start rev-search | — | — | — | Ignored |
| Ctrl+G | — | — | — | Abort and restore the draft | — |
| Ctrl+U / Ctrl+K | Cut to line start / line end | Same | Same | — | Ignored |
| Alt+↑ / Alt+↓ | Jump to the previous or next turn in the output pane (not history) | Same | Same | Same | — |
| Ctrl+Shift+↑ / ↓ | Resize the input (1–6 rows; 3 by default; submit resets it) | Same | Same | Same | — |

### Ctrl+C and interrupt

Ctrl+C is an app-level key (`services/keys.py`) with this order. The first row that applies wins:

1. Text is selected: copy it.
2. Shell mode and a command is running: kill the command ("Command interrupted").
3. Shell mode and no command is running: clear the line.
4. A command is running outside shell mode: kill it.
5. An interrupt overlay is visible: dismiss it.
6. No agent is running: clear the line if it has text; otherwise exit the app.
7. An agent is running: nothing happens.

While an agent runs, Enter queues the message (except `/steer`, which interrupts then queues) and Ctrl+Enter (or Ctrl+S) sends it now and interrupts the agent. Esc (with no overlay open) or Ctrl+Shift+C interrupts without sending. A second Ctrl+Shift+C within 2 seconds exits the app.

### Not yet stated

- Where a `!` command's output appears. The doc does not trace `_svc_bash`.
- What the user sees for a multi-line paste of more than 80 characters beyond the flash hint.

---

## Canonical composer mocks

The frame is structural; the mocks below pin down what the surface looks like for the most common cube cells. Skin colors are not represented; structure and glyphs are. The leading glyph in each box (`❯ $ ⟲ ⊞ ⊘`) is a *schematic* depiction of the sibling `#input-chevron` Label — in the live UI the chevron lives in its own widget adjacent to the TextArea, not inside the box.

```
NORMAL · NATURAL · NONE                   (idle, no history match)
┌─────────────────────────────────────────────────────────────┐
│ ❯ Type a message · @file · /cmd · $skill · !shell           │
└─────────────────────────────────────────────────────────────┘
   (no legend bar)
   (byte-exact match to `input/widget.py:_idle_placeholder` default — audit LOW-4 2026-05-16)

NORMAL · NATURAL · GHOST                  (history suggestion offered)
┌─────────────────────────────────────────────────────────────┐
│ ❯ git stat·us --short                                       │
└─────────────────────────────────────────────────────────────┘
  suggestion  ·  Tab accept  ·  → accept                        ← legend (one-shot)

NORMAL · SLASH · OVERLAY                  (slash-command picker open)
   ┌───────────────────────┐ ┌───────────────────┐
   │ /commit               │ │ git commit helper │  ← SlashDescPanel
   │ /clear   ▮            │ │ Clear screen      │
   │ /diff                 │ └───────────────────┘
   └───────────────────────┘
┌─────────────────────────────────────────────────────────────┐
│ ⊞ /cl_                                                      │
└─────────────────────────────────────────────────────────────┘
  @file  ·  Tab accept  ·  Enter accept  ·  Esc cancel  ·  Ctrl+U clear line  ·  Ctrl+K cut to end            ← legend (LEGEND_ENTRIES["completion"] byte-exact; `=` notation replaced by space per _build_markup format)

BASH · NATURAL · NONE                     (shell passthrough)
┌─────────────────────────────────────────────────────────────┐
│ $ !ls -la                                                   │
└─────────────────────────────────────────────────────────────┘
  shell mode  ·  Tab path  ·  Enter run  ·  ⌃C clear              ← legend

REV_SEARCH · NATURAL · GHOST_BIDIR        (Ctrl+R recall)
┌─────────────────────────────────────────────────────────────┐
│ ⟲ git commit -m foo                                         │
│   └─prefix─┘└─query─┘└─suffix─┘                             │
└─────────────────────────────────────────────────────────────┘
  rev-search  ·  ↑↓ cycle  ·  Esc accept  ·  ⌃G abort  ·  1/3 matches  ← legend + status

LOCKED · — · NONE                         (browse mode or undo prompt)
┌─────────────────────────────────────────────────────────────┐
│ ⊘ locked  ·  Esc to close                                   │
└─────────────────────────────────────────────────────────────┘
  Esc close                                                       ← legend
```

Note: browse mode sets `disabled` without refreshing the placeholder or `_mode`. In the undo prompt the interrupt-overlay hint wins the placeholder. The text displayed in each live state is unverified.

These mocks are not skinned; every shipped skin substitutes hue, never structure or glyph.

---

## MODE axis — regimes the composer is behind

`InputMode` is defined in `hermes_cli/tui/input/_mode.py`. Resolver: `HermesInput._compute_mode()` in `widget.py`. It is the *single* place precedence is decided, and the precedence is **load-bearing**:

```
LOCKED  >  REV_SEARCH  >  BASH  >  COMPLETION  >  NORMAL
```

Reordering breaks the chevron/legend/placeholder display, because each subscriber reads `_mode` and assumes the higher-precedence regime has already been resolved out.

The "Cause" column names what *makes the gate true*; the "Resolver gate" column names the boolean predicate `_compute_mode()` actually reads. Confusing the two is the §2 drift in nutshell. Legend and placeholder string literals in this table are byte-exact with code (`InputLegendBar.LEGEND_ENTRIES` and `_refresh_placeholder()` respectively).

| MODE | Cause (user/service action) | Resolver gate (`_compute_mode()`) | Chevron | Legend (canonical from `LEGEND_ENTRIES`) | Placeholder source | Notes |
|------|-----------------------------|-----------------------------------|---------|-----------------------------------|--------------------|-------|
| `NORMAL` | default | (no other gate true) | `❯` (accent) | (hidden, except A12 ghost legend) | `_idle_placeholder` | KIND axis still active; ghost may show |
| `BASH` | text begins with `!` plus a word character, matched by `_BASH_PREFIX_RE` (`!\w`, no `lstrip()`; toggles `--bash-mode` class via `on_text_area_changed`) | `self.has_class("--bash-mode")` | `$` | `shell mode  ·  Tab path  ·  Enter run  ·  ⌃C clear` | `! shell mode  ·  Enter runs  ·  Ctrl+C clear` | KIND restricted: SKILL_INVOKE suppressed at `detect_context` level; SLASH_COMMAND is structurally unreachable because `^/` cannot match text that starts with `!` (no explicit mode guard; drift §8) |
| `REV_SEARCH` | `Ctrl+R` action sets `_rev_mode = True` | `getattr(self, "_rev_mode", False)` | `⟲` | `rev-search  ·  ↑↓=cycle  ·  Esc=accept  ·  Ctrl+G=abort` | `_idle_placeholder` (RSG-5: status flash on hint-bar instead) | Bidirectional ghost reflects matched entry; overlay disabled; saves draft to `_rev_saved_value` |
| `COMPLETION` | `_show_completion_overlay()` mounts overlay with `--visible` | `self._completion_overlay_visible()` is true | `⊞` | `@file  ·  Tab=accept  ·  Enter=accept  ·  Esc=cancel` | (unchanged from underlying mode) | Asymmetric: this is the only mode where the placeholder does **not** change — see drift §1 |
| `LOCKED` | the undo prompt (`services/watchers.py`) and browse mode (`services/browse.py`) set `self.disabled = True`; an agent run does not set it (grep-verified; live-app behavior unverified) | `self.disabled` | `⊘` | `Esc close` | `locked  ·  Esc to close` | `_set_input_locked(True)` sets `self.disabled = True` and stashes prior value in `_pre_lock_disabled`. `_set_input_locked(False)` restores `disabled` from the stash. Lock and disabled are coupled; the distinction is internal (lock has stash semantics, plain `disabled` assignment does not). Corrected 2026-05-12 (see drift §2). The placeholder is written only when `_refresh_placeholder` runs with `disabled`; live display unverified. |

**`_compute_mode` priority table** (higher rows win):

| `disabled` | `_rev_mode` | `--bash-mode` class | `assist` | Resolved `InputMode` |
|---|---|---|---|---|
| True | any | any | any | LOCKED |
| False | True | any | any | REV_SEARCH |
| False | False | True | any | BASH |
| False | False | False | OVERLAY | COMPLETION |
| False | False | False | other | NORMAL |

**Subscribers to MODE:**
- `_sync_chevron_to_mode()` — reads `_CHEVRON_GLYPHS[mode]` and `_CHEVRON_VAR[mode]`, updates `#input-chevron` Label.
- `_sync_legend_to_mode()` — looks up `key = _LEGEND_KEY[mode]` (host-side) and calls `InputLegendBar.show_legend(key)`. Legend literals are owned by `InputLegendBar.LEGEND_ENTRIES`, not by any host-side string table.
- `_refresh_placeholder()` — placeholder priority chain: LOCKED > BASH > ERROR (orthogonal, see §ASSIST) > IDLE.
- CSS classes — `--bash-mode`, `--locked` toggle on/off the host widget.

**Mode is reactive but not history-tracked.** There is no transition log; debugging mode oscillation requires logging in `watch__mode()`.

---

## KIND axis — what the user is typing

`KIND` is the completion context: a structural classification of the current text + cursor position. It is computed by `detect_context()` (module-level in `completion_context.py`) and stored on `HermesInput._current_trigger: CompletionTrigger` (always populated; the initial value is a `CompletionTrigger(NONE, "", 0)` placeholder).

| KIND (enum value) | Pattern | Dispatch | Overlay class |
|---|---|---|---|
| `NONE` | pre-detect sentinel; first keystroke replaces it | (none) | — |
| `NATURAL` | none of the sigil patterns below | no overlay; ghost text may apply | — |
| `SLASH_COMMAND` | `^/[\w-]*$` (entire value; fragment = `value[1:]` — no capture group, sliced by hand) at pos 0 (early branch in `_update_autocomplete`, single-line only — `'\n' not in value` guard). `detect_context()` has no BASH guard for this kind; suppression in BASH is structural, because `^/` cannot match text that starts with `!` (drift §8). REV_SEARCH and LOCKED suppress detection upstream by gating `_update_autocomplete` itself. | `_show_slash_completions(fragment)` — fuzzy rank against `_slash_commands` | `--slash-only` (hides preview, shows `SlashDescPanel`) |
| `SLASH_SUBCOMMAND` | `^/([\w-]+)\s+([\w-]*)$` | `_show_subcommand_completions()` — per-command subcommand list | `--slash-only` |
| `PATH_REF` | `@<fragment>` at token boundary | `_show_path_completions(fragment)` — `PathSearchProvider.search()` (debounced 120ms, threaded). Fragment's leading sigil is recovered from `_current_trigger.start`. | (no class) |
| `PLAIN_PATH_REF` | `./`, `../`, `~/` at token start | same path provider | same |
| `ABSOLUTE_PATH_REF` | `/abs/path` after whitespace (not slash-cmd) | same | same |
| `SKILL_INVOKE` | `$<fragment>` (suppressed in BASH mode at `detect_context` level) | `app._open_skill_picker(seed_filter=fragment, trigger_source='prefix')` — app-level picker, **not** inline overlay | n/a (different surface) |

**Re-entry guard.** `_AutocompleteMixin._update_autocomplete()` returns early if `new_trigger == self._current_trigger`. The comment in code calls it out explicitly: *"prevents `watch_items` → refresh → `watch_value` re-entry loop"*. This is **not** a debounce (the debounce is the separate 120ms timer on the path branch); it only suppresses redundant dispatch when the same trigger is re-derived from the same text+cursor. Each typed/deleted character produces a different fragment, so deletion-and-retype walks through a sequence of distinct triggers and refires dispatch normally.

**KIND is partially gated by MODE.**
- In `BASH`: `SKILL_INVOKE` is suppressed at the `detect_context(bash_mode=True)` level. `SLASH_COMMAND` has no explicit gate: the pattern `^/` needs `/` at column 0, and BASH mode needs `!` at column 0, so the two cannot both match. PATH kinds remain eligible. (See drift §8.)
- In `REV_SEARCH` and `LOCKED`: `_update_autocomplete` early-returns; no detection happens.
- In `NORMAL` and `COMPLETION`: all kinds are eligible.

Path completions (triggered by a trailing `/` or `~/`) defer the OVERLAY transition: the widget remains in NORMAL MODE until the first completion batch arrives. This avoids a brief flicker to MODE=COMPLETION if the path resolves instantly. CMO3-10. CMO3-10a. During the `_path_overlay_pending=True` window `_completion_overlay_active_for_navigation()` returns False (because `assist` is still NONE), so Up/Down key handlers route to history navigation, not overlay navigation. This is correct: the overlay has no items yet. The pending window ends when the first completion batch promotes `assist` to OVERLAY.

---

## ASSIST axis — what the composer offers back

ASSIST is the umbrella for what the composer offers back. The persistent values (`NONE`, `GHOST`, `GHOST_BIDIR`, `OVERLAY`, `PICKER`) live on the `assist` reactive; the two flash rows are transient feedback-service channels. The table lists:

| ASSIST | Surface | Source state | Mutually exclusive with |
|--------|---------|--------------|-------------------------|
| `NONE` | nothing | (default) | — |
| `GHOST` | trailing dim suffix in TextArea | `self.suggestion` non-empty (ad-hoc str attribute set on the `HermesInput` instance by `_HistoryMixin`; not a Textual `TextArea` field — see drift §11) | OVERLAY, PICKER (cleared when those open) |
| `GHOST_BIDIR` | dim prefix + real query text + dim suffix, all rendered via `render_line` override in TextArea | `self.suggestion_prefix` non-empty OR (`self.suggestion` non-empty AND `_rev_mode`); source: `HermesInput.suggestion_prefix` reactive + `TextArea.suggestion`; rendering path differs from `GHOST` (uses `Strip.join` in `render_line`) | OVERLAY, PICKER |
| `OVERLAY` | floating `CompletionOverlay` above input | `assist == AssistKind.OVERLAY` (no DOM read; see SPEC-ASS) | GHOST, PICKER |
| `PICKER` | full-screen skill picker | `SkillPickerOverlay` mounted in app | GHOST, OVERLAY |
| `HINT_FLASH` | transient row via `app.feedback.flash()` | no observable predicate — fire-and-forget through the feedback service queue (composer cannot answer "is HINT_FLASH active?"); see drift §4 | (overlays others) |
| `ERROR_FLASH` | placeholder takeover (with leading `⚠` glyph) | `error_state: str \| None` reactive | overridden by BASH placeholder; LOCKED overrides both (priority chain in `_refresh_placeholder()` is `disabled > --bash-mode > error_state > idle`) |

**Mutual exclusion is enforced at write-time, not by a resolver.** Opening the overlay clears `suggestion`; entering REV_SEARCH clears `suggestion`. The `SKILL_INVOKE` branch opens the picker but does **not** explicitly call `_hide_completion_overlay`, relying on the prior `_show_path_completions` / `_show_slash_completions` not having run for a `$`-prefixed fragment — coexistence is structurally improbable rather than guarded (see drift §1b). `_resolve_assist()` is the central single write site (drift §4, closed); flashes sit outside it.

**GHOST eligibility rules** (`_HistoryMixin.update_suggestion()`):

1. Text is ≥ 2 chars.
2. Cursor is at end of last line.
3. A history entry starts with current text (single-line) or its last-line suffix matches a history entry's last line (multi-line).
4. The candidate is not equal to current text (single-line) or to the current last line (multi-line) — prevents zero-length ghost.

For multi-line input, only the last line's suffix is suggested; suggestion clears if cursor moves off the last line.

5. In MODE=REV_SEARCH, both `suggestion_prefix` and `suggestion` are computed from the matched history entry around the typed query: prefix = entry text before the query match, suffix = entry text after the match. Query must be single-line; paste of multi-line text exits rev-mode.

**A12 one-shot legend gate.** `_ghost_legend_shown` is set the first time GHOST is offered in a session and never re-flips. Intent: keep the legend bar quiet after the user has learned the affordance. Side effect: clearing all history does not re-arm the legend — see drift §5.

---

## Channels — how the cube reaches the user

Same four channels as the tool-block frame. Every signal must be carried in **at least two** channels (the redundancy contract):

### Visual channel
- Chevron color (CSS var per MODE).
- Host CSS classes currently in use: `--bash-mode`, `--locked`. (REV_SEARCH has no class today — drift §6.)
- `CompletionOverlay --visible`, `--slash-only`, `--narrow`.
- `VirtualCompletionList` shimmer rows during PathSearchProvider walk.
- Border/background remain skin-driven; no per-mode overrides.

### Glyph channel
- Chevron glyph (`❯ $ ⟲ ⊞ ⊘`) — primary MODE indicator.
- Sigil prefixes the user types (`/`, `@`, `./`, `~/`, `$`, `!`) — primary KIND indicator.
- Ghost text rendered as TextArea suffix in muted style — primary GHOST indicator.

### Motion channel
- Input height resize (Ctrl+Shift+Up/Down, 1–6 rows) flashes "Input height: N" via `app._flash_hint()`.
- Hint flashes (paste size, unknown slash, completion accept nudge) appear as transient rows above input.
- `VirtualCompletionList` shimmer animation while PathSearchProvider is searching.
- No animation on submit, clear, or mode change. (Deliberate — see Design voice.)

### A11y channel
- Placeholder text is the dominant a11y surface; it carries MODE and ERROR_FLASH state in plain words.
- Legend bar text is read by screen readers when shown.
- ARIA roles on overlay/list/picker are inherited from Textual primitives; no custom labels today (drift §16).

**Redundancy table** (signal → channels):

Each row encodes one signal; cells in *italics* indicate a downstream signal carried by another axis (e.g. SLASH triggers OVERLAY, OVERLAY flips MODE → COMPLETION, which flips the chevron — the chevron in that row is downstream, not native to KIND).

| Signal | Visual | Glyph | Motion | A11y |
|--------|:------:|:-----:|:------:|:----:|
| MODE = LOCKED | --locked CSS | ⊘ chevron | — | placeholder text |
| MODE = BASH | --bash-mode CSS | $ chevron | — | placeholder text |
| MODE = REV_SEARCH | `--rev-search` CSS + GHOST_BIDIR visual | ⟲ chevron | — | hint-bar status flash (RSG-5) |
| KIND = SLASH_COMMAND | overlay --visible | `/` sigil | — | legend bar (*via MODE = COMPLETION*) |
| KIND = PATH_* | overlay --visible | `@` / `./` / `~/` sigil | shimmer rows | legend bar (*via MODE = COMPLETION*) |
| ASSIST = GHOST | dim suffix | ghost text glyphs | — | A12 legend (one-shot) |
| ASSIST = GHOST_BIDIR | dim prefix + query + dim suffix | bidir ghost glyphs | — | hint-bar status (RSG-5) |
| ASSIST = OVERLAY | overlay `--visible` | (overlay frame) | mount/unmount | legend bar (*via MODE = COMPLETION*) |
| ASSIST = PICKER | full-screen mount | (picker frame + sigil `$`) | mount/unmount | (Textual default ARIA — drift §16) |
| ASSIST = HINT_FLASH | (transient row visual) | flash glyph | flash mount/unmount | (text content) |
| ASSIST = ERROR_FLASH | (none) | leading `⚠` in placeholder | — | placeholder text |

ERROR_FLASH currently carries on **only one** channel (glyph-in-placeholder). REV_SEARCH now carries on three channels (GHOST_BIDIR visual, ⟲ chevron, hint-bar status flash) — redundancy contract met. See drift §7 for ERROR_FLASH remaining gap.

---

## Cross-surface couplings

The composer is not self-contained; it routes through the app for several capabilities. These couplings are the boundary of this concept — touching them means revising this doc *and* whatever else owns them.

| Coupling | Direction | Mechanism |
|----------|-----------|-----------|
| `PathSearchProvider` walk results | provider → app → input | `Batch` message, sibling-to-sibling via `HermesApp.on_path_search_provider_batch` (see `reference_path_search_routing.md`) |
| Skill picker open/close | input → app | `app._open_skill_picker(seed_filter, trigger_source) -> bool`; returns `False` if picker could not be opened (e.g. already active), triggering a rollback to `AssistKind.NONE` via `_resolve_assist_to_none()` (CMO4-7). |
| Submission dispatch | input → app → services | `HermesInput.Submitted` → `_svc_keys.dispatch_input_submitted()` |
| Feedback flashes | input → app | `app.feedback.flash()` / `app._flash_hint()` |
| History file I/O | input → disk | `~/.hermes/.hermes_history`, rewritten atomically via tempfile + `os.replace` on every submit; duplicates deduplicated at write time (corrected 2026-05-12; see drift §10 closed) |
| Lock from undo or browse | services → input | `watchers.py` (undo prompt) and `browse.py` (browse mode) set `disabled`; the undo path also calls `_set_input_locked(True)`. No code path locks the composer because an agent run started (live-app behavior unverified). |
| Drag-drop file paths | terminal → input | `parse_dragged_file_paste()` → `FilesDropped` message |

**TextArea inheritance.** `HermesInput` extends Textual's `TextArea`. This gives undo/redo (50 checkpoints), multi-line, paste handling, and the `suggestion` field for ghost text. Most TextArea API is used as-is; the composer overrides `_on_paste`, `action_cursor_right`, and key bindings.

---

## Contracts that touch other concepts

The composer is one of several surfaces with cross-cutting rules. Where this doc and another concept overlap, the **other** concept owns the rule and this doc cites it.

- **Lock contract.** `MODE = LOCKED` is set by the undo prompt and by browse mode. No code path locks the composer because an agent run started (live-app behavior unverified). While an agent runs the composer stays editable: Enter queues (except `/steer`), Ctrl+Enter or Ctrl+S sends now.
- **Hint flash queue.** `app.feedback.flash()` is the same service the tool-block subsystem uses. Composer hints share the queue; double-flashes are deduplicated by the feedback service, not by `HermesInput`.
- **Focus ring on overlay.** `CompletionOverlay` and any future input-adjacent overlays MUST follow the F7 focus-ring pattern (`.--focus-highlight`) once UX Audit F is implemented. Today the overlay does not have a focus ring distinct from the list-row highlight.
- **Skin tokens.** Chevron colors, ghost-text dim, legend muted color all resolve through the active skin (`SkinColors` / `DESIGN.md`). New tokens specific to the composer must follow the A4 opacity tier rule (UX Audit A).
- **ASSIST axis scope (CC-12).** The `assist: reactive[AssistKind]` field on `HermesInput` is the single source of truth for the persistent ASSIST state (`NONE`, `GHOST`, `OVERLAY`, `PICKER`). Transient channels (hint flashes, error flashes) are NOT ASSIST states — they are feedback-service concerns. `_resolve_assist()` is the single write site; no other method may assign `self.assist` directly. This boundary was established by SPEC-ASS (2026-05-02).

---

## Known drift / gotchas

These are not bugs — they are the gaps the frame exposes. Each is a candidate for a future spec. Owner tags identify which subsystem must own the fix.

1. **COMPLETION mode does not change the placeholder.** ~~Every other mode rewrites the placeholder; COMPLETION leaves the underlying mode's placeholder visible while the overlay floats above. Structural cause: `_refresh_placeholder()` does not consult `_completion_overlay_visible()`.~~ **CLOSED 2026-05-02** — superseded by `assist: reactive[AssistKind]` (SPEC-ASS). `_refresh_placeholder()` now reads `self.assist == AssistKind.OVERLAY` and leaves the placeholder unchanged for OVERLAY (by design — the overlay visual is sufficient); PICKER gets a `(skill)` placeholder.

   **1b.** ~~Related: opening the skill picker (`PICKER` ASSIST) on a `$`-fragment does not explicitly dismiss an inline overlay if one is somehow still mounted. Coexistence is structurally improbable but not guarded.~~ **CLOSED 2026-05-02** — `_resolve_assist()` is now the single write site and tears down the previous ASSIST state (calling `_hide_completion_overlay()` when current is OVERLAY) before activating PICKER.  *Owner: composer.*

2. ~~**`--locked` CSS class is decoupled from `disabled` (and from MODE).** `_set_input_locked()` adds the `--locked` class and re-runs `_refresh_placeholder()`, but the locked-text branch only fires when `disabled=True` — and `_set_input_locked` does **not** flip `self.disabled`.~~ **CLOSED 2026-05-12** — `_set_input_locked(True)` sets `self.disabled = True`; `_set_input_locked(False)` restores the stashed `disabled` value (`input/widget.py` (`_set_input_locked`, `_pre_lock_disabled`), CMP-4); see drift §20 for the possible stuck lock. Lock and disabled are coupled; `_compute_mode()` resolves `LOCKED` from `self.disabled` as before.  *Owner: composer + services.*

3. *(Removed in v0.2 — was misdescribed; the equality guard does not block delete-and-retype because intermediate keystrokes change the trigger.)*

4. ~~**ASSIST has no central resolver.** `GHOST`, `OVERLAY`, `PICKER`, `HINT_FLASH`, `ERROR_FLASH` are mutually exclusive (mostly) but the exclusion is enforced at each write site. A central `_resolve_assist()` would replace several inline guards and make 1b structurally impossible.~~ **CLOSED 2026-05-02** — `_resolve_assist()` refactored to single-write-site pattern; `self.assist = target` is the only assignment site, protected by `AssistWriteVisitor` AST gate in tests (SPEC-ASS).  *Owner: composer.*

5. **A12 ghost-legend gate is one-shot per session.** Once shown, never shown again. Clearing history does not re-arm. Consider tying the gate to "first ghost in *this* session has been seen" with explicit reset.  *Owner: composer.*

6. ~~**REV_SEARCH host-widget visual is empty; chevron color is the only visual signal beyond glyph.**~~ **CLOSED 2026-05-16** — `--rev-search` CSS class is present in `input/_history.py` (`action_rev_search` adds it, `_exit_rev_mode` removes it). The class gate is structural; skins may use it for a border-side or background tint. Redundancy contract is met: chevron glyph (glyph channel) + `--rev-search` host class (visual channel) + placeholder text (a11y channel).  *Owner: composer + skin (token).*

7. **ERROR_FLASH carries on a11y placeholder + a single inline `⚠` glyph; no border, no motion, and it is suppressed under BASH or LOCKED.** The leading `⚠` is one glyph signal but it does not survive when BASH or LOCKED takes over the placeholder, so the redundancy gap is mode-conditional. A misclick on Esc clears it silently regardless.  *Owner: composer + feedback service.*

8. **BASH suppression of SLASH is structural, not an explicit gate.** Corrected 2026-10-12: the earlier "CLOSED 2026-05-16" claim of a `self._mode is not InputMode.BASH` guard does not match the code. `detect_context()` takes `bash_mode` only for `SKILL_INVOKE`. SLASH is suppressed because `^/` and `!\w` cannot both match at column 0. The fragility remains: a future SLASH pattern that allows a leading `!` would reach BASH mode.  *Owner: composer.*

9. ~~**Bash mode triggers on any leading `!`.**~~ **CLOSED 2026-05-16 (audit LOW-1)** — Bash mode triggers on `!\w` (any `!` followed by a word character). CMP-11 added a first-entry hint and Backspace-at-col-1 escape hatch. Pasting `! foo` (space after `!`) no longer trips BASH; `!important` still does. **Evidence:** `_BASH_PREFIX_RE = re.compile(r"!\w")` in `input/_constants.py`, applied in `on_text_area_changed` (`widget.py`).  *Owner: composer.*

10. ~~**History dedup is in-memory only; the on-disk file accumulates duplicates.** `_save_to_history()` appends to `~/.hermes/.hermes_history` (no rewrite). Duplicates are collapsed only at next `_load_history()`.~~ **CLOSED 2026-05-12** — `_save_to_history()` deduplicates at write time: removes the prior identical entry from the in-memory `self._history` list, then rewrites the file atomically via tempfile + `os.replace`. No append path remains; no duplicate can accumulate on disk. Cost is O(N) per submit (N = history length), acceptable up to the default 5000-entry cap. Comparison remains content-exact (`==`); trailing-whitespace variants still create distinct slots.  *(Note: chord trigger via `Alt+$` REMOVED 2026-05-02 — use `$` prefix only. `SkillPickerOverlay` docstring updated to remove chord references.)*  *Owner: composer (`_history.py`).*

11. ~~**`suggestion` field is an ad-hoc dynamic attribute.** Set with `# type: ignore[attr-defined]` at every write site; not declared on `HermesInput` or any base class. Works, but fragile under typing tools and inheritance changes.~~ **CLOSED 2026-05-02** — `suggestion` field declared at class level in `widget.py` (line 89: `suggestion: str = ""`). *Owner: composer.*

12. ~~**Rev-search placeholder is set once, not on every keystroke.**~~ **CLOSED 2026-05-16 (audit MED-2)** — `widget.py:1006-1008` (`watch__rev_query` → `_refresh_placeholder()`) and `_history.py:350,365` (`_rev_search_find` → `_refresh_placeholder()`) refresh the placeholder on every `_rev_query` reactive write and on every `_rev_search_find` traversal. The drift item is stale. *(Original text: "Subsequent ↑/↓ during rev-search update `_rev_query` but the placeholder is not re-rendered until exit.")*  *Owner: composer.*

13. ~~**Mid-word completion accept blocked.**~~ **CLOSED 2026-05-12** — mid-word accept is the intentional behaviour. `action_accept_autocomplete()` splices at `trig.start`/`cursor_position` regardless of cursor position; no cursor-at-end check exists in `_autocomplete.py`.

14. ~~**Paste handler does not maintain focus explicitly.**~~ **CLOSED 2026-05-16 (audit LOW-2)** — `self.focus()` runs in `_on_paste` only when `len(event.text) > 80` (the flash-paste path). The other flash channels do not re-focus; this is intentional — large-paste flash is the only path that visibly steals focus elsewhere. **Evidence:** `widget.py:776-781`.  *Owner: composer + feedback service.*

15. **Draft stash leak (rev-search no-op exit). PARTIALLY CLOSED 2026-05-16 (audit MED-3).** `_draft_stash` is cleared at three sites: (1) `action_submit()`, (2) `_exit_rev_mode()` (explicit clear), (3) `on_text_area_changed` when `text != _draft_stash` and `_history_idx == -1` (passive clear on user keystroke). **Remaining leak:** entering rev-search and exiting without typing or matching any entry leaves the stale stash because rev-search sets `_history_loading=True` (suppressing `on_text_area_changed`) and exits via the no-match path that does not call `_exit_rev_mode`. **Recommended close:** clear `_draft_stash` at the start of `action_rev_search` (mirrors `_exit_rev_mode`); deferred to v1.5.  *Owner: composer.* **CLOSED v1.5 (2026-05-16 composer-rollback-races spec CO-2).** Fixed by adding `self._draft_stash = None` at the start of `action_rev_search` entry (the `if not self._rev_mode:` branch).

16. **No custom ARIA on overlay/list/picker. INTENTIONALLY OPEN** — candidate for future spec; no current implementation. Re-evaluate when a11y review begins. Inherited Textual primitives may be sufficient for screen readers, but the doc cannot make that claim without an audit.  *Owner: composer.*

17. **Alt+Up / Alt+Down in composer = output-pane turn jump.** These bindings delegate to `app.action_jump_turn_prev()` / `app.action_jump_turn_next()`. They are composer-owned bindings that proxy the app-level turn navigation; they do not navigate history entries. `_history_navigate_skip_cmds` (which would have skipped `/` and `!` entries) was removed in TAUD-7 as it had no binding and no production callers.

18. ~~**No code path locks the composer because an agent run started; the LOCKED legend and placeholder named a dead key.** `LEGEND_ENTRIES["locked"]` was `⌃C interrupt` and the placeholder was `running…  ·  Ctrl+C to interrupt`, but plain Ctrl+C does nothing while an agent runs, and `disabled` is set only by the undo prompt and browse mode. Live-app behavior unverified.~~ **CLOSED 2026-10-12** — `2026-10-12-composer-locked-interrupt-text-spec.md` changed the text to `Esc close` and `locked  ·  Esc to close`. *Owner: composer + services.*

19. **Status bar and keymap help name `Ctrl+C` as interrupt.** `widgets/status_bar.py` (uses of `KEY_CTRL_C`), and the help tables `Interrupt agent  Ctrl+C` (wide) and `Interrupt  Ctrl+C` (narrow) at `hermes_cli/tui/widgets/overlays.py` (the wide and narrow keymap tables). Same false promise as §18. The keymap help tables also omit the send-now keys. Grep finds no running-state placeholder text in `hermes_cli/tui`; do not add a claim about one. Not fixed here; check `test_help_keymap_wiring.py` when fixed. *Owner: status bar and help overlay.*

20. **Possible stuck lock after the undo prompt.** `services/watchers.py` (undo-prompt lock block) sets `disabled = True` before `_set_input_locked(True)`, so `_pre_lock_disabled` stashes `True`; `:749-751` then restores `disabled = True` on dismissal (`input/widget.py` (`_set_input_locked`, `_pre_lock_disabled`)). Derived from reading the code; not run. Not fixed here. *Owner: input lock service.*

---

## Glossary

- **Composer** — canonical name for the surface this doc describes. Implementation class: `HermesInput` (extends Textual `TextArea`). Doc uses "composer" throughout; "input" / "input surface" / "prompt-entry" are not synonyms but informal references.
- **Chevron** — the leading single-glyph marker (`#input-chevron` Label) that primarily encodes MODE.
- **Ghost text** — fish-shell-style trailing suffix offered by `_HistoryMixin.update_suggestion()`, accepted with Tab or `→`. Stored on the ad-hoc `self.suggestion` attribute.
- **Legend bar** — single-row affordance strip below the input (`InputLegendBar`), driven by MODE. Canonical strings live in `InputLegendBar.LEGEND_ENTRIES`. Legend strings are programmatically assembled from `[(key, desc), ...]` tuples joined with `_SEP = " [dim]·[/dim] "`, not stored as flat literals.
- **CompletionTrigger** — frozen dataclass in `completion_context.py`. Fields: `context: CompletionContext`, `fragment: str`, `start: int`, `parent_command: str`. The initial `NONE`-context placeholder is constructed in `HermesInput.__init__`; subsequent values come from `detect_context()` (module-level function), which itself never returns `NONE`.
- **CompletionContext** — enum in `completion_context.py`. Values listed in this doc in **semantic-group order**: `NONE, NATURAL, SLASH_COMMAND, SLASH_SUBCOMMAND, PATH_REF, PLAIN_PATH_REF, ABSOLUTE_PATH_REF, SKILL_INVOKE`. The source file declares them in numeric-enum order (`NONE, SLASH_COMMAND, PATH_REF, NATURAL, PLAIN_PATH_REF, ABSOLUTE_PATH_REF, SLASH_SUBCOMMAND, SKILL_INVOKE`); both orders are valid, but the doc uses semantic order throughout for readability.
- **Slash-only mode** — `CompletionOverlay` CSS class that hides the preview pane and shows the `SlashDescPanel` instead.
- **A12 gate** — the one-shot ghost-legend show flag (`_ghost_legend_shown`).
- **Lock** — composer state set by `_set_input_locked()` (toggles `--locked` CSS class, sets `self.disabled = True`). Coupled to `self.disabled`: `_compute_mode()` resolves `MODE = LOCKED` solely from `self.disabled`. Unlock restores the stashed `disabled` value (`input/widget.py` (`_set_input_locked`, `_pre_lock_disabled`), CMP-4); see drift §20 for the possible stuck lock. Corrected 2026-05-12; see drift §2 (closed) and CMP-M3.
- **`error_state`** — reactive `str | None` on `HermesInput`. Drives ERROR_FLASH placeholder takeover. Cleared by Esc.
- **`_rev_mode`** — boolean instance flag set by `Ctrl+R` and cleared on accept/abort. Read by `_compute_mode()` to resolve `MODE = REV_SEARCH`.

---

## Changelog

Each version-bump entry must list: axis additions/changes, drift items added or closed, code references touched, and any inter-concept boundary changes.

- **v1.8 (2026-10-13)** — queue by default and send-now keys. Axis changes: none. Drift items added or closed: §19 amended (help tables omit the send-now keys). Code references touched: `services/keys.py`, `input/widget.py`. Inter-concept boundary changes: none.
- **v1.7 (2026-10-12)** — LOCKED text spec. Axis changes: none (MODE trigger text corrected: undo prompt and browse mode lock the composer; no agent-run lock found). Drift: §18 closed; §19 and §20 added. Code references touched: `input/widget.py`, `widgets/input_legend_bar.py`. Inter-concept boundary changes: none. Also corrected the LOCKED Legend cell, the Esc Locked cell, and the unlock-restore statements.
- **v1.6 (2026-10-12)** — user-perspective audit, approved by the user. Added §"User view" (sigil table, completion-list empty states, keys-by-state table, Ctrl+C order) and drift §18 (locked legend promises Ctrl+C interrupt; code does not). Also made these factual corrections: ASSIST axis row, ASSIST intro, and the "no central resolver" sentences now match `_resolve_assist()` and `AssistKind` (drift §4 closed 2026-05-02); `GHOST_BIDIR` listed; BASH trigger is `!\w` with no `lstrip()`; drift §8 reopened as "structural, not an explicit gate" because `_autocomplete.py` has no `InputMode.BASH` guard; header version aligned with the v1.5 changelog entry.
- **v1.5 (2026-05-17)** — RSG (rev-search inline ghost spec):
  - Updated `suggestion_prefix` reactive field added to `HermesInput`; parallel to `TextArea.suggestion`; drives bidir ghost prefix rendering via `render_line` override.
  - Added `GHOST_BIDIR` row to ASSIST table: source state `suggestion_prefix non-empty OR (suggestion non-empty AND _rev_mode)`; rendering via `Strip.join` in `render_line`.
  - Added rule 5 to GHOST eligibility rules: REV_SEARCH mode computes prefix+suffix from matched history entry.
  - Updated REV_SEARCH mock to show bidir ghost (`prefix + query + suffix`) with hint-bar status line.
  - Updated MODE table REV_SEARCH row: placeholder source → `_idle_placeholder`; Notes → "Bidirectional ghost reflects matched entry".
  - Closed redundancy-contract gap for REV_SEARCH (now carries on 3 channels: GHOST_BIDIR visual, ⟲ chevron, hint-bar status flash).
  - Bumped version: 1.4 → 1.5.
- **v1.4 (2026-05-16)** — misc-med-app-composer spec:
  - Closed §9 (BASH `!\w` trigger) — wording updated to reflect the CMP-11 narrowing (audit LOW-1).
  - Closed §12 (rev-search placeholder refresh) — already implemented via `watch__rev_query` and `_rev_search_find` refresh hooks (audit MED-2).
  - Closed §14 (paste focus drift) — current focus behaviour documented; no code change (audit LOW-2).
  - Closed §15 (draft stash leak) — cause corrected to name `on_text_area_changed` as the third clear site; remaining leak scoped to no-op rev-search exit (audit MED-3).
  - Annotated §16 (custom ARIA) as INTENTIONALLY OPEN to prevent accidental closure in future sweeps (audit LOW-6).
  - Updated placeholder mock to byte-exact match `_idle_placeholder` default (audit LOW-4).
  - Bumped version: 1.3 → 1.4.
- **v1.3 (2026-05-16)** — CO-7 (composer-polish spec): closed drift §6 (`--rev-search` host class confirmed in `_history.py`), §8 (BASH/SLASH suppression is now explicit not coincidental — `_autocomplete.py` mode guard added). Updated ASSIST OVERLAY source state from `--visible` CSS class read to `assist == AssistKind.OVERLAY` reactive (SPEC-ASS). Fixed NORMAL·SLASH·OVERLAY mock legend to match `LEGEND_ENTRIES["completion"]` byte-exact (space not `=` between key and desc). Added `_open_skill_picker(...) -> bool` with rollback note to cross-surface coupling table.
- **v1.2 (2026-05-14)** — CMO4-16: `_path_overlay_pending` cleared by promotion to `AssistKind.OVERLAY` (CMO3-10, `_resolve_assist` OVERLAY branch) in addition to `_hide_completion_overlay`. Promotion to OVERLAY also clears `_path_overlay_pending` (CMO3-10); a slash/skill overlay supersedes any pending path promotion. Path-search batches in flight are dropped via the same `_path_search_token` bump that runs on completion-overlay hide.
- **v1.1 (2026-05-12)** — TAUD-7: §17 added (Alt+Up / Alt+Down in composer = output-pane turn jump). `_history_navigate_skip_cmds` (skip `/` and `!` history entries) removed from `_HistoryMixin` — never wired to a binding. `action_history_prev_prompt` / `action_history_next_prompt` renamed to `action_jump_turn_prev_from_composer` / `action_jump_turn_next_from_composer` to match actual behaviour. Closes TAUD-16 COMP-18 deferral.
- **v1.0 (2026-04-28)** — review pass 7 (second consecutive gate-met pass: 0 HIGH / 0 MED / 2 LOW). Applied both LOWs (line-number reference replaced with anchor citation; SLASH_COMMAND regex pattern shape clarified — no capture group, fragment sliced via `value[1:]`). Status flipped DRAFT → APPROVED.
- **v0.7 (2026-04-28)** — review pass 6 fixes (gate met). BASH cause now correctly says "after `lstrip()`"; BASH placeholder string made byte-exact with code (double-spaces around `·`); table preamble pins both legend AND placeholder strings as byte-exact. Drift §8 reformulated to avoid the misleading "after lstrip" framing — now names the asymmetry explicitly. Drift §2 description corrected to reflect that `_set_input_locked` calls `_refresh_placeholder()` but the locked-text branch is gated on `disabled` (which the setter does not flip).
- **v0.6 (2026-04-28)** — review pass 5 fixes. Drift §8 rewritten: BASH/SLASH suppression is coincidental (value-shape predicates are mutually exclusive), not "implementation contradicts comment". Names the fragility (predicate independence) and proposes the explicit-gate fix. KIND SLASH row + BASH MODE row updated to match. ASSIST table HINT_FLASH source state explicitly named as "no observable predicate".
- **v0.5 (2026-04-28)** — review pass 4 fixes. Replaced phantom `_LEGEND_TEXT[mode]` with actual `_LEGEND_KEY[mode] → InputLegendBar.show_legend(key)` flow. Drift §1 expanded to require a `_completion_overlay_active` reactive mirror (avoids hot-path query). Drift §6 + redundancy table credit chevron color as visual signal; gap is "no host-widget visual" not "no visual". KIND SLASH row narrowed: "regardless of `_bash_mode`" not "regardless of MODE" — REV_SEARCH/LOCKED suppress upstream. COMPLETION mock legend made byte-exact with `LEGEND_ENTRIES["completion"]`.
- **v0.4 (2026-04-28)** — review pass 3 fixes. Mock GHOST legend made byte-exact (`suggestion · Tab=accept · →=accept`). Added preamble note that mock chevrons are schematic (live UI uses sibling Label widget). Drift §10 corrected to acknowledge in-memory-only dedup with file-level accumulation. ASSIST = ERROR_FLASH placeholder priority inverted (BASH wins, LOCKED wins over both); redundancy table + drift §7 updated to credit the leading `⚠` glyph and note mode-conditional suppression. Drift §8 now cites the contradicting `_autocomplete.py` docstring. Drift §1 names structural fix (priority-chain insertion). KIND table: SLASH single-line guard noted; handler renamed to `on_text_area_changed` (no underscore). OVERLAY source-state cites `_completion_overlay_visible()` predicate. Glossary: `CompletionTrigger` clarified — `detect_context()` never returns NONE.
- **v0.3 (2026-04-28)** — review pass 2 fixes. Split MODE table "Trigger" into "Cause / Resolver gate" columns to disentangle user action from `_compute_mode` predicate. Made all legend literals byte-exact with `InputLegendBar.LEGEND_ENTRIES` (double-spaces around `·`). Removed phantom `--rev-search` CSS class from channel listing (lives only as drift §6). Fixed GHOST eligibility rule 4 wording for multi-line case. Added rows for ASSIST = OVERLAY / PICKER / HINT_FLASH to redundancy table; clarified KIND chevron-via-MODE downstream signal. Added drift §16 (no custom ARIA). Cited `_save_to_history()` in drift §10. Pinned semantic-group enum ordering and noted it in glossary. Corrected lock-from-streaming coupling direction (`services → app → input`).
- **v0.2 (2026-04-28)** — review pass 1 fixes. Corrected MODE = LOCKED resolver gate (`self.disabled`, not `_set_input_locked`). Replaced abstract KIND names with literal `CompletionContext` enum values (added `NONE`). Replaced legend literals with canonical strings from `InputLegendBar.LEGEND_ENTRIES`. Fixed `CompletionTrigger.context` field name and `detect_context()` function name throughout. Dropped phantom `prefix='@'` kwarg from `_show_path_completions` reference. Removed misdescribed drift §3; added §1b (PICKER/OVERLAY coexistence), §8 (BASH does not suppress SLASH), §11 (suggestion field is ad-hoc). Added "UX intent per axis" section. Added owner tags to all drift items. Added `error_state`, `_rev_mode`, `Composer` to glossary. Tightened ASSIST ↔ TextArea language.
- **v0.1 (2026-04-28)** — initial draft. Frame named: MODE × KIND × ASSIST. 13 drift items catalogued. Status: DRAFT, awaiting first review pass.
