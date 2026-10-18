# Native tools concept

**Status:** DRAFT
**Version:** 0.1
**Date:** 2026-10-18
**Source baseline:** `dev` at `b63b05f6be7`
**Scope:** host-side use of external native binaries (`rg`, `fd`, `fzf`,
`xclip`, `bat`, `delta`) and the theme data that styles them
**Authority:** proposed; existing owners retain authority until an approved
ownership transfer.

Hermes already calls fast native binaries, but each call site has its own
probe, fallback, timeout, and parser. No one can switch a backend, compare
two backends, or see which binary version ran. Styled output from `bat`,
`delta`, and `fzf` also ignores the active skin. This concept defines one
native tool set: named capabilities, swappable backends, one probe and
selection rule, a bench and parity check, and a theme bridge from the skin.
It proposes direction only. Concrete changes belong to linked specs.

## Purpose and scope

The concept has three goals:

1. A user or developer can switch the backend for one capability with one
   setting and see the result without a code change.
2. A bench command compares backends on the same input. It checks output
   parity before it compares speed.
3. Native tools are an acceleration. A missing or broken binary degrades
   speed, not features.

Included: the host plane (defined below), capability and backend
vocabulary, probe and selection rules, the bench, and the theme bridge.

Excluded:

- Tool-block layout, PHASE, KIND, and DENSITY. `docs/concept.md` owns them.
- Body renderer contracts. `docs/renderers-concept.md` owns them. This
  concept only proposes backends that a renderer can call.
- The execution-environment plane. `tools/file_operations.py` owns it
  (`ShellFileOperations._has_command`, line 616). See NT-D1.
- Installing binaries for users. See NT-D3.

## Authority and related contracts

| Contract or fact | Current owner and clause | Proposed relationship or transfer | Unresolved decision |
| --- | --- | --- | --- |
| Agent `search_files` backend choice (`rg`, `grep`, `find`) | `tools/file_operations.py:1576` `_search_files`, `:1701` `_search_content` | Retain. Runs in the execution environment, not on the host. | NT-D1 |
| `@` file completion list (`rg`, `fd`) | `hermes_cli/commands.py:1561` | Transfer the backend list and probe to the registry. Caller keeps cache policy. | None |
| Context reference file list (`rg --files`) | `agent/context_references.py:477` `_rg_files` | Transfer the backend call to the registry. | None |
| TUI path completion walk (`os.scandir`) | `hermes_cli/tui/path_search.py:119` `PathSearchProvider._walk` | Add a native `FILE_LIST` backend. Worker model stays in `path_search.py`. | None |
| Fuzzy ranking semantics (contiguous substring) | `hermes_cli/tui/fuzzy.py:32` `fuzzy_rank` | Retain. `fzf --filter` is a semantic variant (NT-I5). | NT-D5 |
| Clipboard write and read | `hermes_cli/tui/osc52.py`, `hermes_cli/services/clipboard.py`, `hermes_cli/clipboard.py`, `cli.py:17775` | Transfer the Linux tool probe (`wl-copy`, `xclip`, `xsel`) to the registry. OSC 52 stays in `osc52.py`. | None |
| Diff body styling | `docs/renderers-concept.md`; `hermes_cli/tui/body_renderers/diff.py` | Retain. A `delta` backend needs a renderers-concept decision. | NT-D2 |
| Syntax highlighting (Pygments through Rich) | `docs/renderers-concept.md`; skin `syntax-theme` var (`hermes_cli/tui/theme_manager.py:183`) | Retain. A `bat` backend needs the same decision. | NT-D2 |
| Skin palette | `docs/project_skin_palette_spec.md` | Retain. The theme bridge reads the palette and writes native theme files. | NT-D4 |
| OSC 8 hyperlinks | `hermes_cli/tui/osc8.py` | Retain. Native output with OSC 8 links passes through NT-I3. | None |

## Vocabulary and boundaries

| Term | Meaning and boundary | Owner |
| --- | --- | --- |
| Host plane | Code that runs in the Hermes process on the user machine: TUI, classic CLI, completion, clipboard, renderers. | This clause |
| Environment plane | Code that runs commands in the agent execution environment (`tools/environments/`: local, Docker, SSH, Modal, and others). A host binary does not exist there. | `tools/file_operations.py` |
| Capability | One named job with one typed result, for example `FILE_LIST` returns a list of relative paths. A capability does not name a binary. | This concept, table "Capabilities" |
| Backend | One way to do a capability: a Python implementation or a native binary with an argv builder, an output parser, a minimum version, and a timeout. | Proposed registry module |
| Probe | One lookup of a binary: `shutil.which` path plus parsed `--version`. | Proposed registry module |
| Selection | The backend that a capability uses in this process, from the setting `auto` or a backend name. | Proposed registry module |
| Semantic variant | A backend whose result differs from the reference backend by design, for example subsequence instead of contiguous matching. | NT-I5 |
| Parity check | A comparison of normalized backend results on the same input before timing. | Bench |
| Bench run | One timed comparison of all available backends for one capability on a fixed corpus. | Bench |
| Theme bridge | Code that converts the active skin palette to native theme input: a `bat` `.tmTheme`, `delta` options, an `fzf --color` string. | NT-D4 |
| Base16 palette | 16 color slots `base00` to `base0F` with roles defined by tinted-theming `styling.md`. A possible exchange format for the theme bridge. | tinted-theming, external |

### Capabilities

The table lists candidate capabilities. "Reference" is the backend whose
result defines correct output for the parity check.

| Capability | Result type | Reference backend | Native backends | Notes |
| --- | --- | --- | --- | --- |
| `FILE_LIST` | relative paths, `.gitignore` aware | Python walk with ignore rules | `rg --files`, `fd -t f` | Python walk at baseline does not read `.gitignore` (see bench). |
| `CONTENT_SEARCH` | `(path, line, text)` matches | Python `re` scan | `rg --json` | Host plane only, for example a future TUI search. Agent search stays in the environment plane. |
| `FUZZY_FILTER` | ranked candidates with match spans | `fuzzy_rank` | `fzf --filter` | Semantic variant. Opt-in only. |
| `CLIPBOARD_WRITE` | success flag | OSC 52 | `wl-copy`, `xclip`, `xsel` | Already present at four sites. |
| `CLIPBOARD_READ` | text or image bytes | none | `wl-paste`, `xclip -o` | No Python reference exists. |
| `SYNTAX_STYLE` | Rich `Text` | Rich `Syntax` with Pygments | `bat --color=always` parsed by `Text.from_ansi` | Blocked by NT-D2. |
| `DIFF_STYLE` | Rich `Text` lines | `DiffRenderer` | `delta --color-only` parsed by `Text.from_ansi` | Blocked by NT-D2. |
| `PICKER` | one selected item | Textual overlay | interactive `fzf` | Classic CLI only, or under `App.suspend()`. Never inside a mounted Textual screen. |

`prettybat` (bat-extras) needs one formatter per language (`prettier`,
`shfmt`, `black`, `clang-format`, `rustfmt`). It is not a capability in
this draft. `yaml2json` (debrouwere) is rejected: version 0.3.0 fails on
Node.js 22 with `primordials is not defined`, and PyYAML 6.0.3 is already a
pinned dependency in `pyproject.toml`.

## Model and responsibilities

```
consumer ──capability call──▶ registry ──selection──▶ backend ──▶ typed result
                                 │                       │
                              probe cache           subprocess (argv, timeout)
                                 │
                             bench / parity
```

| Component or actor | Owns | Receives from | Must preserve |
| --- | --- | --- | --- |
| Registry (proposed `hermes_cli/native_tools/`) | Capability list, backend descriptors, minimum versions, selection | Settings, probe cache | NT-I1, NT-I2, NT-I8 |
| Backend descriptor | argv builder, output parser, timeout, output limit | Registry | NT-I3, NT-I6 |
| Consumer (completion, clipboard, renderer) | When to call and what to do with the result | Registry | Calls a capability, never builds argv itself |
| Bench (proposed `hermes native bench`) | Corpus, parity check, timing report | Registry | NT-I5, NT-I9 |
| Theme bridge | Native theme files and flags from the skin | Skin palette owner | NT-I4 |

The selection setting is one value per capability: `auto` or a backend
name. `auto` picks the fastest backend that passed parity on the last bench,
else the first available native backend that is not a semantic variant,
else the reference. The setting key name is open (NT-D6).

## Lifecycle and interactions

| Current state | Event and condition | Responsible actor | Next state and observable effect | Rejected or stale event behavior |
| --- | --- | --- | --- | --- |
| Unprobed | First capability call in the process | Registry, in a worker thread | Probed: path and version cached | A second call during the probe waits for the same result. |
| Probed | Binary missing, or version below minimum | Registry | Selection falls to the next backend; one `warning` log | No retry until the process restarts or the user runs the bench. |
| Selected | Backend call fails, times out, or output does not parse | Registry | Call returns the reference result for this call; `warning` log with `exc_info` | Selection does not change silently. Three failures in one process demote the backend and log it. |
| Selected | User changes the setting | Registry | New selection for the next call | Calls in progress finish on the old backend. |
| Any | Bench run | Bench | Report written; `auto` uses the new ranking | A backend that fails parity is never chosen by `auto`. |

## Invariants

| Clause ID | Condition and required behavior | Observable violation | Enforcement or verification owner |
| --- | --- | --- | --- |
| NT-I1 | Each capability that a core path uses has a reference backend in Python, except `CLIPBOARD_READ` and `PICKER`. A missing binary never disables a feature. | A feature fails or hides when a binary is absent. | Open gap: unit test with an empty `PATH`. |
| NT-I2 | Each binary is probed at most once per process. No probe or backend subprocess runs on the Textual event loop thread. | Input lag during a probe; repeated `--version` calls in a trace. | Open gap: invariant gate in `tests/tui/test_invariants.py`. |
| NT-I3 | Native output never goes to the terminal as raw bytes while Textual owns the screen. ANSI output is parsed to Rich `Text` first. `Text.from_ansi` keeps OSC 8 links as `link` styles (checked 2026-10-18). | Screen corruption; escape codes in transcript text. | Open gap: renderer test. |
| NT-I4 | Styled native output uses colors from the active skin through the theme bridge. No backend hardcodes a native theme name. | `bat` or `delta` output keeps its default colors after a skin change. | Open gap; blocked by NT-D4. |
| NT-I5 | `auto` never selects a semantic variant. A user must name it. | Completion results change after a binary is installed. | Bench parity check. |
| NT-I6 | Every backend subprocess uses an argv list without a shell, a timeout from a monotonic clock, and a byte limit on output. | A hung binary blocks a worker; unbounded memory. | Open gap: registry unit test. |
| NT-I7 | Host probe results never decide behavior in the environment plane. | The agent calls `rg` in a container that lacks it because the host has it. | `tools/file_operations.py` probes in the environment. |
| NT-I8 | Each backend declares its minimum version once, in the registry. | Two modules disagree on a minimum version. | Code review; rule 15 of `CLAUDE.md`. |
| NT-I9 | The bench compares normalized results before it reports timing. A backend that fails parity gets no speed rank. | A faster backend is ranked although it returns other results. | Bench. |

## Failure and recovery

| Failure ID | Trigger | Observable failure and risk | Recovery actor and action | Contract or verification owner |
| --- | --- | --- | --- | --- |
| NT-F1 | Binary not on `PATH` | Slower reference path; no data risk | Registry selects the next backend; user installs the binary | NT-I1 |
| NT-F2 | Binary version changes output format | Parser error; empty results if unhandled | Registry falls back for the call and logs; bench parity flags the backend | NT-I6, NT-I9 |
| NT-F3 | Binary hangs, for example `xclip` without an X server | Worker blocked until timeout | Timeout kills the process; registry falls back | NT-I6 |
| NT-F4 | Native output contains control sequences other than SGR and OSC 8 | Wrong layout in a renderer | Parser strips unknown sequences before `Text.from_ansi` | NT-I3 |
| NT-F5 | Skin has no palette for the theme bridge | Native colors do not match the skin | Bridge uses the reference backend for styling | NT-I4 |

## Compatibility and adoption

Each step keeps the current behavior as the default until the bench shows
parity.

1. Add the registry, probe cache, and `hermes native status` (lists each
   capability, backend, path, and version). No behavior change.
2. Move the existing call sites in the authority table to the registry.
   Output must stay equal; existing tests are the check.
3. Add `hermes native bench`. Store reports with RFC 3339 UTC timestamps
   and binary versions.
4. Add the `FILE_LIST` native backend to TUI path completion behind `auto`.
5. After NT-D2 and NT-D4: theme bridge, then `bat` and `delta` as opt-in
   styling backends.
6. After NT-D5: `fzf --filter` as an opt-in fuzzy variant; interactive
   `fzf` picker in the classic CLI.

### Bench baseline (observation)

Host: Linux Mint 22.2, x86_64. Repository: this checkout. Median of 5 runs,
2026-10-18. Script: session scratch file, not tracked.

| Capability | Backend | Median | Result count |
| --- | --- | --- | --- |
| `FILE_LIST` | Python `os.walk`, fixed ignore set | 149.8 ms | 48,291 files |
| `FILE_LIST` | `rg --files` 14.1.1 | 12.0 ms | 7,308 files |
| `FILE_LIST` | `fd -t f` 10.5.0 | 29.4 ms | 7,308 files |
| `FUZZY_FILTER`, query `panel` | `fuzzy_rank` | 0.7 ms | 97 hits |
| `FUZZY_FILTER`, query `panel` | `fzf --filter` 0.74.5 | 4.3 ms | 1,431 hits |

Two lessons follow. First, the `FILE_LIST` rows fail parity: the Python
walk does not read `.gitignore`. Speed numbers alone mislead. Second,
`fzf --filter` is slower at this size because process start costs about
4 ms, and it returns other matches (subsequence). A native backend wins only
when work per call is larger than the process start cost.

### Installed versions (observation, 2026-10-18)

| Tool | Version | Path | Source |
| --- | --- | --- | --- |
| ripgrep | 14.1.1 | `/usr/bin/rg` | system package |
| fd | 10.5.0 | `~/.local/bin/fd` | GitHub release, musl build |
| fzf | 0.74.5 | `~/.local/bin/fzf` | GitHub release |
| xclip | 0.13 | `/usr/bin/xclip` | system package |
| delta | 0.20.1 | `~/.local/bin/delta` | GitHub release, musl build |
| bat | 0.26.1 | `~/.local/bin/bat` | GitHub release, musl build |
| bat-extras (`prettybat`, `batgrep`, `batdiff`, others) | 2024.08.24 | `~/.local/bin/` | GitHub release |
| prettier (for `prettybat`) | 3.9.10 | npm global | npm |

## User scenarios and contract checks

| Scenario | Shared clauses | Observable outcome | Spec or check owner |
| --- | --- | --- | --- |
| User types `@` in a large repository without `fd` or `rg` | NT-I1 | Completion works, slower | Open gap |
| User sets `FILE_LIST` to `fd` and runs the bench | NT-I5, NT-I9 | Report shows parity and median time per backend | Open gap |
| User switches skin while a `delta` diff is visible | NT-I4 | New diffs use the new skin colors | Blocked by NT-D2, NT-D4 |
| Agent runs in Docker without `rg`; host has `rg` | NT-I7 | Agent search uses `grep` in the container | `tools/file_operations.py` |
| `xclip` hangs without an X server | NT-I6 | Copy falls back to OSC 52 after the timeout | Open gap |

## Known drift and open decisions

| ID and kind | Source or evidence | Gap or unresolved question | Required disposition and owner |
| --- | --- | --- | --- |
| NT-D1, decision | `tools/file_operations.py:616` | Does the environment plane join the registry, for example to bench `rg` against `grep` inside Docker? | User decision |
| NT-D2, decision | `docs/renderers-concept.md`, `body_renderers/diff.py` | `DiffRenderer` has hunk widgets, collapse, and word diff. A `delta` backend produces flat lines. Is native styling a body backend, or only a theme source for the Rich path? | User decision; renderers-concept owner |
| NT-D3, decision | Installs in this draft are user-local and manual | Does Hermes download pinned binaries with checksums, or use only what is on `PATH`? | User decision |
| NT-D4, decision | tinted-theming `styling.md`, `base16-schemes` | Is base16 the exchange format between skins and native themes? Skins would import or export a 16-slot palette; the bridge writes a `bat` `.tmTheme` (`bat cache --build`), `delta` options, and `fzf --color`. | User decision; skin palette owner |
| NT-D5, decision | Bench baseline above | Keep contiguous `fuzzy_rank`, or offer subsequence matching? | User decision; `docs/composer-concept.md` owner |
| NT-D6, unknown | None | Setting key name and location, for example `native_tools.<capability>` in `config.yaml` | Spec author |
| NT-D7, observation | `fuzzy_rank` returned 97 hits for `panel` over 7,308 paths | The match set looks smaller than a plain substring count. The cause is not checked. | Check before any fuzzy parity work |

## Review and change control

Follow [project concept rules](../AGENTS.md#spec-structure-and-concepts).
This draft has no review. Approval does not authorize implementation or
approve dependent specs.

## Changelog

- 2026-10-18: Draft v0.1. Capabilities, backend model, invariants NT-I1 to
  NT-I9, failures NT-F1 to NT-F5, open decisions NT-D1 to NT-D7, bench
  baseline, installed versions.
