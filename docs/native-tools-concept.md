# Native tools concept

**Status:** APPROVED
**Version:** 0.6
**Date:** 2026-10-18
**Source baseline:** `dev` at `bfe0aa0156e`
**Scope:** use of external native binaries (`rg`, `fd`, `fzf`, `xclip`,
`bat`, `delta`) on the host and in agent execution environments, and the
theme data that styles them; evaluation of additional candidates below
**Authority:** approved shared contracts; existing runtime owners retain
authority until an approved implementation transfers ownership.

Hermes already calls fast native binaries, but each call site has its own
probe, fallback, timeout, and parser. No one can switch a backend, compare
two backends, or see which binary version ran. Styled output from `bat`,
`delta`, and `fzf` also ignores the active skin. This concept defines one
native tool set: named capabilities, swappable backends, pinned binaries,
one probe and selection rule, a bench with a parity check, and a theme
bridge from the skin. It proposes direction only. Concrete changes belong
to linked specs.

## Purpose and scope

The concept has four goals:

1. A user or developer can switch the backend for one capability with one
   setting and see the result without a code change.
2. A bench command compares backends on the same input. It checks output
   parity before it compares speed.
3. Hermes runs pinned binary versions where it can install them.
4. Native tools are an acceleration. A missing or broken binary degrades
   speed, not features.

Included: both planes (defined below), capability and backend vocabulary,
binary pinning, probe and selection rules, the bench, and the theme bridge.

Excluded:

- Tool-block layout, PHASE, KIND, and DENSITY. `docs/concept.md` owns them.
- Body renderer contracts. `docs/renderers-concept.md` owns them. This
  concept only proposes backends that a renderer can call.

## Authority and related contracts

| Contract or fact | Current owner and clause | Proposed relationship or transfer | Unresolved decision |
| --- | --- | --- | --- |
| Agent `search_files` backend choice (`rg`, `grep`, `find`) | `tools/file_operations.py:1576` `_search_files`, `:1701` `_search_content`, `:616` `_has_command` | Transfer the backend list and parser to the registry. Probes run in the environment through its argv executor contract (NT-I7). | None |
| `@` file completion list (`rg`, `fd`) | `hermes_cli/commands.py:1561` | Transfer the backend list and probe to the registry. Caller keeps cache policy. | None |
| Context reference file list (`rg --files`) | `agent/context_references.py:477` `_rg_files` | Transfer the backend call to the registry. | None |
| TUI path completion walk (`os.scandir`) | `hermes_cli/tui/path_search.py:119` `PathSearchProvider._walk` | Add a native `FILE_LIST` backend. Worker model stays in `path_search.py`. | None |
| Fuzzy ranking | `hermes_cli/tui/fuzzy.py:32` `fuzzy_rank` (contiguous substring) | Replace with `fzf --filter`. Delete `fuzzy_rank` after migration. | None |
| Clipboard write and read | `hermes_cli/tui/osc52.py`, `hermes_cli/services/clipboard.py`, `hermes_cli/clipboard.py`, `cli.py:17775` | Transfer the Linux tool probe (`wl-copy`, `xclip`, `xsel`) to the registry. OSC 52 stays in `osc52.py`. | None |
| Diff body structure | `docs/renderers-concept.md`; `hermes_cli/tui/body_renderers/diff.py` | Retain. See "Diff renderer decision". | None |
| Syntax highlighting (Pygments through Rich) | `docs/renderers-concept.md`; skin `syntax-theme` var (`hermes_cli/tui/theme_manager.py:183`) | Retain. See "Syntax highlighting decision". | None |
| Skin palette | `docs/project_skin_palette_spec.md`; opaque colors only (`hermes_cli/tui/theme_manager.py:160` strips alpha) | Retain. Base16 import and export need a change by that owner. | None |
| Settings | `hermes_cli/config.py` `DEFAULT_CONFIG` | Add a top-level `native_tools` section. | None |
| Downloaded binaries | `tools/tirith_security.py` (downloads `releases/latest`, checks SHA-256) | The registry owns the pin manifest for native tools. Tirith keeps its own path. | NT-D5 |
| OSC 8 hyperlinks | `hermes_cli/tui/osc8.py` | Retain. Native output with OSC 8 links passes through NT-I3. | None |

## Vocabulary and boundaries

| Term | Meaning and boundary | Owner |
| --- | --- | --- |
| Host plane | Code that runs in the Hermes process on the user machine: TUI, classic CLI, completion, clipboard, renderers. | This clause |
| Environment plane | Code that runs commands in the agent execution environment (`tools/environments/`: local, Docker, SSH, Modal, and others). | This clause; execution stays in `tools/file_operations.py` |
| Capability | One named job with one typed result, for example `FILE_LIST` returns a list of relative paths. A capability does not name a binary. | Table "Capabilities" |
| Backend | One way to do a capability: a Python implementation or a native binary with an argv builder, an output parser, a pinned version, and a timeout. | Registry |
| Pin manifest | One tracked file with, for each binary and platform: version, download URL, and SHA-256. | Registry (NT-I8) |
| Managed binary | A binary that Hermes installed from the pin manifest into `$HERMES_HOME/bin`. | Registry |
| Probe | One lookup of a binary in one plane: path plus parsed `--version`. | Registry |
| Selection | The backend that a capability uses, from the setting `auto` or a backend name. | Registry |
| Parity check | A comparison of normalized backend results on the same input before timing. | Bench |
| Bench run | One timed comparison of all available backends for one capability on a fixed corpus. | Bench |
| Theme bridge | Code that converts the active skin palette to native theme input: a `bat` `.tmTheme`, `delta` options, an `fzf --color` string. | Registry, reading the skin palette owner |
| Base16 palette | 16 opaque color slots `base00` to `base0F` with roles from tinted-theming `styling.md`. The exchange format of the theme bridge. | tinted-theming, external |
| Degraded filter | Case-insensitive substring filter without ranking. `FUZZY_FILTER` uses it only when `fzf` is unavailable. | NT-I5 |

### Capabilities

"Reference" is the backend whose result defines correct output for the
parity check.

| Capability | Result type | Reference backend | Other backends | Planes |
| --- | --- | --- | --- | --- |
| `FILE_LIST` | relative paths, `.gitignore` aware | `rg --files` | `fd -t f`; Python walk with ignore rules | host, environment |
| `CONTENT_SEARCH` | `(path, line, text)` matches | `rg --json` | `grep -rnH`; Python `re` scan | host, environment |
| `FUZZY_FILTER` | ranked candidates with match spans | `fzf --filter` | degraded filter | host |
| `CLIPBOARD_WRITE` | success flag | OSC 52 | `wl-copy`, `xclip`, `xsel` | host |
| `CLIPBOARD_READ` | text or image bytes | none | `wl-paste`, `xclip -o` | host |
| `DIFF_STYLE` | per-line Rich `Text` styles for `DiffRenderer` | `DiffRenderer` skin colors | `delta --color-only` | host |
| `PICKER` | one selected item | Textual overlay | interactive `fzf` | host; Textual overlay runs inside Textual; interactive `fzf` runs in classic CLI or under `App.suspend()` |

`fzf` needs no Python matcher. Release 0.74.5 ships binaries for Linux
(amd64, arm64, armv5 to armv7, and four other architectures), macOS,
Windows, Android arm64, FreeBSD, and OpenBSD, with
`fzf_0.74.5_checksums.txt`. Managed installation requires a verified manifest
asset for the target platform. Without one, preserve the declared fallback under NT-F7. The
[installation spec](../specs/2026-10-18-native-tools-install-spec.md) owns
the supported platform matrix and asset verification.

`bat` and `prettybat` (bat-extras) are not capabilities. See "Syntax
highlighting decision". `yaml2json` (debrouwere) is rejected: version
0.3.0 fails on Node.js 22 with `primordials is not defined`. PyYAML 6.0.3
is already pinned in `pyproject.toml`.

### Diff renderer decision

Evidence, 2026-10-18: `delta` 0.20.1 on a 60-line diff from this
repository, `--width=100`, and a source read of
`hermes_cli/tui/body_renderers/diff.py`.

| Feature | *WINNER* `DiffRenderer` | `delta` |
| --- | --- | --- |
| Focusable, collapsible hunks; file stats; density and hunk-aware truncation | yes | no; static text |
| Word-level emphasis | yes, `difflib` on tokens | yes |
| Skin colors | yes | only through the theme bridge |
| Cost per call | in process | 14.5 ms to 18.9 ms, mostly process start |

| Feature | `DiffRenderer` | *WINNER* `delta` |
| --- | --- | --- |
| Syntax colors inside the diff | no | yes; 9 distinct foreground colors on one added file |
| Line numbers | no; the gutter shows only `+`, `-`, space | yes, `--line-numbers` |
| Side-by-side | no | yes, `--side-by-side` |
| OSC 8 file links | no | yes, `--hyperlinks` |

Neither renderer does strictly more. `DiffRenderer` keeps the structure
because only it provides the interactive hunk widgets. `delta --color-only`
keeps one output line per input line (checked: 60 lines in, 60 lines out),
so `DIFF_STYLE` can supply syntax colors per line without a change to the
structure. Line numbers can come from hunk headers in Python. Side-by-side
is out of scope.

### Syntax highlighting decision

Evidence, 2026-10-18: `bat` 0.26.1 against Rich `Syntax` with Pygments,
theme Monokai, line numbers, width 120, median of 3 to 5 runs. Rich
`Syntax` is used by `code.py`, `json.py`, `fallback.py`, `skill.py`, and
`streaming.py` in `hermes_cli/tui/body_renderers/`.

| Input | Rich `Syntax` | `bat` | `bat` and `Text.from_ansi` |
| --- | --- | --- | --- |
| `hermes_cli/tui/fuzzy.py`, 76 lines | 3.2 ms | 17.4 ms | 24.3 ms |
| `hermes_cli/tui/body_renderers/diff.py`, 573 lines | 36.6 ms | 45.1 ms | 79.2 ms |
| `cli.py`, 18,463 lines | 1,202.5 ms | 1,001.4 ms | 1,989.8 ms |

| Feature | Rich `Syntax` | `bat` |
| --- | --- | --- |
| Languages | 597 Pygments lexers | 183 |
| Streaming chunks (`streaming.py`) | in process | one process per chunk |
| Distinct token styles, Python | 8 | 10 to 13 |
| Git change markers, file header | no | yes |

Rich `Syntax` stays. After the ANSI parse that Textual needs (NT-I3), `bat`
is slower at every size, and it supports fewer languages. `bat` adds token
detail and Git markers only. The skin `syntax-theme` var keeps styling.

## Additional tool candidates

The user requests this candidate list on 2026-10-18. The linked upstream
pages establish tool identity and purpose. Candidate status does not add a
capability, choose a backend, approve installation, or change a runtime path.
The capability table remains the owner of proposed registry jobs.

### Requested candidates

Each row records a possible use and the question that adoption must resolve.
`mdcat` appears once despite the repeated name in the request.

| Tool and upstream source | Purpose | Possible Hermes use and evaluation question |
| --- | --- | --- |
| [mdcat](https://github.com/swsnr/mdcat) | Render Markdown in a terminal | External document preview. The linked repository is archived and unmaintained (checked 2026-10-18). Evaluate a named maintained fork or support plan, fidelity, terminal support, and cost against Rich and Glow. |
| [lsd](https://github.com/lsd-rs/lsd) | Display directory listings | Human-facing file preview. Check skin colors, icon-free output, and filename handling; styled listings do not define `FILE_LIST` results. |
| [less](https://www.greenwoodsoftware.com/less/) | Page text files and piped output | External long-output viewer. Determine the launch, exit, cancellation, and screen-restoration contract before integration. |
| [lf](https://github.com/gokcehan/lf) | Interactive terminal file manager | Optional file picker. Specify selected-path output and cancellation; a file manager does not replace the transcript or composer. |
| [mdpick](https://github.com/toolleeo/mdpick) | Select code blocks or links from Markdown and copy them to the clipboard | Optional snippet picker. Compare with existing prompt and skill selection; define whether Hermes uses clipboard output or inserts the selection. |
| mdless: [ttscoff](https://github.com/ttscoff/mdless), [raykrueger](https://github.com/raykrueger/mdless), or mdcat's alternate invocation | View Markdown with pagination | Identify the implementation before probing or pinning. The command name alone does not identify a package or runtime. |
| [Asciidoctor](https://github.com/asciidoctor/asciidoctor) (`asciidoctor`) | Convert AsciiDoc documents | Optional documentation build or export. Identify required formats and dependencies; this is a converter, not a Markdown pager. |
| [moor](https://github.com/walles/moor) | Page UTF-8 text from files or pipes | Alternative external pager. Compare reading, search, startup cost, and screen restoration with less. |

`mdcat` documents pagination when invoked as `mdless`. The standalone
projects in the mdless row are separate tools; evaluation must name the
repository and executable together.

### Further candidates

These additions cover adjacent jobs that the requested tools leave open.
They remain alternatives for evaluation, with no preferred backend selected.

| Tool and upstream source | Purpose | Evaluation question |
| --- | --- | --- |
| [Glow](https://github.com/charmbracelet/glow) | Render and browse Markdown in a terminal | Compare with mdcat and mdless for document preview; preserve Textual screen ownership. |
| [eza](https://github.com/eza-community/eza) | Display directory listings | Compare with lsd for human-facing file preview; retain typed paths for programmatic file lists. |
| [Yazi](https://github.com/sxyazi/yazi) | Interactive terminal file manager | Compare with lf for file selection, preview dependencies, cancellation, and selected-path output. |
| [Pandoc](https://pandoc.org/try/) | Convert document formats | Compare required export formats with Asciidoctor; measure dependencies and output fidelity. |
| [Chafa](https://github.com/hpjansson/chafa) | Convert images to terminal graphics or character art | Evaluate optional image previews, terminal protocols, and bounded output before adding a renderer backend. |
| [jq](https://jqlang.org/manual/) | Filter and transform JSON | Evaluate structured inspection and export jobs; retain the current Python parsers until a spec defines a consumer and fallback. |
| [yq, mikefarah implementation](https://github.com/mikefarah/yq) | Process YAML and other structured formats | Evaluate configuration inspection. Identify this implementation explicitly and compare YAML semantics with the existing PyYAML owner. |

### Adoption evidence

A linked implementation spec must name the consumer and plane, typed result
or interactive result, fallback, exact dependency pins, and checks before
adopting a candidate. Measure comparable jobs under NT-I9; record unsupported
features rather than asserting parity between different products.

Interactive viewers and file managers need the same screen-ownership decision
as `PICKER`: classic CLI or explicit `App.suspend()`. Noninteractive rendering
inside Textual stays subject to NT-I3 and NT-I4. A candidate cannot replace the
primary Textual transcript, composer, or terminal.

No candidate install, probe, benchmark, integration test, or runtime acceptance
runs for this documentation update. Availability, release assets, dependency
pins, and maintenance suitability remain unverified adoption work, except for
the upstream archive status recorded above.

## Model and responsibilities

```
consumer ──capability call──▶ registry ──selection──▶ backend ──▶ typed result
                                 │                       │
                   pin manifest, probe cache     subprocess (argv, timeout)
                                 │                 host or environment
                             bench / parity
```

| Component or actor | Owns | Receives from | Must preserve |
| --- | --- | --- | --- |
| Registry (proposed `hermes_cli/native_tools/`) | Capability list, backend descriptors, pin manifest, selection | Settings, probe cache | NT-I1, NT-I2, NT-I8 |
| Installer | Download, SHA-256 check, install into `$HERMES_HOME/bin` | Pin manifest | NT-I8, NT-I10 |
| Backend descriptor | argv builder, output parser, timeout, output limit | Registry | NT-I3, NT-I6 |
| Consumer (completion, search tool, clipboard, renderer) | When to call and what to do with the result | Registry | Calls a capability, never builds argv itself |
| Bench (proposed `hermes native bench`) | Corpus, parity check, timing report | Registry | NT-I5, NT-I9 |
| Theme bridge | Native theme files and flags from the skin | Skin palette owner | NT-I4, NT-I11 |

Binary resolution order for one backend: managed binary at the pinned
version, then a `PATH` binary. A `PATH` binary is marked unpinned in
`hermes native status` and in bench reports. In the environment plane,
the registry resolves a `PATH` binary only, unless a spec adds an installer
for that environment.

The selection setting is one value per capability in the `native_tools`
section of `config.yaml`. The key is the capability name in lowercase, for
example `native_tools.file_list: fd`. The value is `auto` or a backend
name. `auto` excludes backends rejected by an eligible parity report at every
selection and fallback step. Among eligible backends, it picks the fastest
passing backend, else the available reference, else the first available
backend in registry order. The [bench spec](../specs/2026-10-18-native-tools-bench-spec.md)
owns report validity; a missing or stale report supplies no ranking or
rejection. The registry spec owns exhaustion behavior.

## Lifecycle and interactions

| Current state | Event and condition | Responsible actor | Next state and observable effect | Rejected or stale event behavior |
| --- | --- | --- | --- | --- |
| Not installed | User runs `hermes native install`, or setup offers it | Installer | Managed binary at the pinned version | A checksum mismatch deletes the download, logs an error, and keeps the old state. |
| Unprobed | First capability call in an execution session and plane | Registry, in a worker thread | Probed: path, version, pinned flag cached under NT-I2 | A second call for the same cache key during the probe waits for the same result. |
| Probed | Binary missing, or version differs from the pin | Registry | Missing: next backend. Version differs: use it, mark unpinned, one `warning` log. | No retry until the process restarts or the user runs the bench. |
| Selected | Configured or automatic invocation fails, times out, or output does not parse | Registry | Try the next eligible backend; log a `warning` with `exc_info`. | The [registry spec](../specs/2026-10-18-native-tools-registry-spec.md#fix) owns plane/session/descriptor failure counters, demotion, refresh/reset, exact overrides, cancellation, and exhaustion. |
| Selected | User changes the setting | Registry | New selection for the next call | Calls in progress finish on the old backend. |
| Any | Bench run | Bench | Report written; `auto` uses the new ranking | While the report remains eligible, `auto` excludes backends that fail parity. Missing or stale reports supply no ranking or rejection. |

## Invariants

| Clause ID | Condition and required behavior | Observable violation | Enforcement or verification owner |
| --- | --- | --- | --- |
| NT-I1 | Each capability that a core path uses has a Python backend, except `CLIPBOARD_READ`, `PICKER`, and `FUZZY_FILTER` (degraded filter only). A missing binary never disables a feature. | A feature fails or hides when a binary is absent. | Open gap: unit test with an empty `PATH`. |
| NT-I2 | Each binary is probed at most once per process, plane, and execution session, until an explicit bench refresh invalidates that cache. No probe or backend subprocess runs on the Textual event loop thread. | Input lag during a probe; repeated `--version` calls for the same session without explicit bench refresh. | Open gap: invariant gate in `tests/tui/test_invariants.py`. |
| NT-I3 | Native output never goes to the terminal as raw bytes while Textual owns the screen. ANSI output is parsed to Rich `Text` first. `Text.from_ansi` keeps OSC 8 links as `link` styles (checked 2026-10-18). | Screen corruption; escape codes in transcript text. | Open gap: renderer test. |
| NT-I4 | Styled native output uses colors from the active skin through the theme bridge. No backend hardcodes a native theme name. | `bat` or `delta` output keeps its default colors after a skin change. | Open gap. |
| NT-I5 | The degraded filter runs only when no `fzf` binary is available. `hermes native status` and a one-time log `warning` name it. | Unranked completion without a visible reason. | Open gap: unit test with an empty `PATH`. |
| NT-I6 | Every probe and noninteractive backend subprocess uses an argv list without a shell, a timeout from a monotonic clock, and a byte limit on output. The [interactive spec](../specs/2026-10-18-native-tools-interactive-spec.md#fix) owns interactive execution, cancellation, and cleanup; its user wait has no ordinary job timeout. | A hung binary blocks a worker; unbounded memory. | Open gap: registry unit test. |
| NT-I7 | A probe result belongs to one plane. Host results never decide environment behavior. | The agent calls `rg` in a container that lacks it because the host has it. | The [registry executor contract](../specs/2026-10-18-native-tools-registry-spec.md#fix) owns environment probes. Unsupported adapters return `unsupported_executor` without spawning; consumers retain their existing path. |
| NT-I8 | The pin manifest is the one owner of each binary version, URL, and SHA-256. Code and documents cite it. | Two modules name different versions of one binary. | Open gap: test that greps for version literals. |
| NT-I9 | The bench compares normalized results before it reports timing. A backend that fails parity gets no speed rank. | A faster backend is ranked although it returns other results. | Bench. |
| NT-I10 | The installer writes a binary only after its SHA-256 matches the manifest. It never installs `latest`. | A managed binary whose hash differs from the manifest. | Open gap: installer test with a corrupted download. |
| NT-I11 | The theme bridge writes only opaque `#RRGGBB` colors. `delta` reads `bat` themes, and `bat` reads alpha `00` as "use terminal palette color number RR" (`sharkdp/bat` `src/terminal.rs`, `to_ansi_color`). | Wrong colors in `delta` output. | Open gap: bridge unit test. |

## Failure and recovery

| Failure ID | Trigger | Observable failure and risk | Recovery actor and action | Contract or verification owner |
| --- | --- | --- | --- | --- |
| NT-F1 | Binary not on `PATH` and not managed | Slower Python path; no data risk | Registry selects the next backend; user runs `hermes native install` | NT-I1 |
| NT-F2 | Binary version changes output format | Parser error; empty results if unhandled | Registry falls back for the call and logs; bench parity flags the backend | NT-I6, NT-I9 |
| NT-F3 | Binary hangs, for example `xclip` without an X server | Worker blocked until timeout | Timeout kills the process; registry falls back | NT-I6 |
| NT-F4 | Native output contains unsupported or malformed escape sequences | Wrong layout in a renderer | Reject the complete native style result and use reference styling for the whole diff. The [styling spec](../specs/2026-10-18-native-tools-styling-spec.md#fix) owns the concrete allowlist; raw native bytes never reach the terminal. | NT-I3 |
| NT-F5 | Skin has no base16 palette | Native colors do not match the skin | Bridge uses the reference backend for styling | NT-I4 |
| NT-F6 | Download fails or SHA-256 differs | No managed binary; supply-chain risk if ignored | Installer deletes the file, logs an error, keeps the `PATH` or Python backend | NT-I10 |
| NT-F7 | No release asset or no claimed executor containment for the host | No managed binary or native execution | With claimed containment, use an unpinned `PATH` binary; on unclaimed hosts, skip native descriptors as `unsupported_executor` and keep Python reference adapters | NT-I8, NT-I6 |

## Compatibility and adoption

Each step keeps current behavior as the default until the bench shows
parity, except step 5, which changes fuzzy matching on purpose.

1. Add the registry, pin manifest, probe cache, and `hermes native status`
   (lists each capability, backend, path, version, and pinned flag).
2. Add `hermes native install` with SHA-256 checks.
3. Move the existing call sites in the authority table to the registry,
   both planes. Output must stay equal; existing tests are the check.
4. Add `hermes native bench`. Store reports with RFC 3339 UTC timestamps
   and binary versions.
5. Switch `FUZZY_FILTER` to `fzf --filter` with the degraded filter, and
   delete `fuzzy_rank`.
6. Add the `FILE_LIST` native backend to TUI path completion.
7. Add the theme bridge, then `DIFF_STYLE` with `delta --color-only`.
8. Add the interactive `fzf` picker in the classic CLI.

### Bench baseline (observation)

Host: Linux Mint 22.2, x86_64. Repository: this checkout. Median of 5 runs,
2026-10-18. Script: session scratch file, not tracked.

| Capability | Backend | Median | Result count |
| --- | --- | --- | --- |
| `FILE_LIST` | Python `os.walk`, fixed ignore set | 149.8 ms | 48,291 files |
| `FILE_LIST` | `rg --files` 14.1.1 | 12.0 ms | 7,308 files |
| `FILE_LIST` | `fd -t f` 10.5.0 | 29.4 ms | 7,308 files |
| `FUZZY_FILTER`, query `panel` | `fzf --filter` 0.74.5 | 4.3 ms | 1,431 hits |

The Python walk fails parity because it does not read `.gitignore`; its
time is not comparable. `fzf --filter` costs about 4 ms per call, mostly
process start. Per-keystroke calls must run in a worker (NT-I2).

### Installed versions (observation, 2026-10-18)

These are manual user-local installs on one machine, not the pin manifest.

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
| User runs `hermes native install`; one download is corrupted | NT-I10 | That binary is not installed; the error names it | Open gap |
| User sets `FILE_LIST` to `fd` and runs the bench | NT-I9 | Report shows parity and median time per backend | Open gap |
| User switches skin while a diff is visible | NT-I4, NT-I11 | New diffs use the new skin colors | Open gap |
| Agent runs in Docker without `rg`; host has `rg` | NT-I7 | Agent search uses `grep` in the container | Registry |
| `xclip` hangs without an X server | NT-I6 | Copy falls back to OSC 52 after the timeout | Open gap |

## Decisions and open items

Resolved by the user on 2026-10-18:

- The environment plane joins the registry (NT-I7 keeps the planes apart).
- `DiffRenderer` stays; `delta` supplies line colors only (see "Diff
  renderer decision").
- Rich `Syntax` stays; `bat` is not used (see "Syntax highlighting
  decision").
- Hermes installs pinned binaries where it can (NT-I8, NT-I10).
- Base16 is the exchange format. Colors stay opaque (NT-I11).
- `fzf` replaces `fuzzy_rank`; no Python matcher (NT-I5).
- Settings live in a `native_tools` section of `config.yaml`.

| ID and kind | Source or evidence | Gap or unresolved question | Required disposition and owner |
| --- | --- | --- | --- |
| NT-D5, observation | `tools/tirith_security.py:346` downloads `releases/latest` | Tirith is an unpinned binary dependency. | Report only; change when the user asks |

## Review and change control

Follow [project concept rules](../AGENTS.md#spec-structure-and-concepts).
The earlier 2026-10-18 candidate review covers only the v0.4 additions and
their shared-contract references. That review left the concept DRAFT; it did
not approve the rest of the concept. Approval does not authorize implementation
or approve dependent specs.

Pass 1: the fresh reviewer reports 0 HIGH, 0 MEDIUM, and 0 LOW findings
(380 lines). Upstream checks then identify 1 MEDIUM factual gap (mdcat's
archive status) and 1 LOW wording issue (mdpick's selection types). Both are
corrected using the linked upstream pages. Runtime checks are not run because
the changes document candidates only.

Pass 2: a fresh reviewer reports 0 HIGH, 0 MEDIUM, and 0 LOW findings
(389 lines). The loop ends. `git diff --check` and a Python document check
pass: 15 candidate rows, each of the eight requested tools once, local link
targets present, and DRAFT status retained. Upstream checks cover mdcat,
mdpick, and the two standalone mdless projects; other external links remain
unverified in this review. Runtime acceptance remains unverified.

### Full concept review, 2026-10-18

The user requests review of the full concept, beyond the candidate-only review
above. [NT-CONCEPT-1](../specs/2026-10-18-native-tools-index.md#execution-plan)
tracks this loop. Success requires zero remaining HIGH, MEDIUM, and LOW
findings and passing document checks. Implementation and runtime acceptance
remain outside scope. Child adoption decisions remain with their named owners.

Shared TUI contracts remain with `docs/concept.md`, "Concurrency invariants"
and "Renderer purity rules"; `docs/renderers-concept.md`, "Lifecycle hooks"
and "Swap semantics"; and `docs/composer-concept.md`, CC-12. This review changes
none of those owners.

Pass 1 reports 0 HIGH, 1 MEDIUM, and 0 LOW findings against 401 lines. The fix
limits the screen-handoff restriction to interactive `fzf`; the reference
Textual overlay keeps Textual screen ownership. No findings are rejected.
Pass 2 checks the revised full concept and shared contracts.

Pass 2 reports 3 HIGH, 2 MEDIUM, and 0 LOW findings against 420 lines.
Fixes align failure counters with the registry owner, distinguish interactive
execution limits, apply parity eligibility throughout automatic selection,
preserve exact-override and cancellation outcomes, and remove the universal
platform guarantee. No findings are rejected. The findings concern shared
boundaries across sections; splitting does not resolve these contradictions.
Pass 3 checks the revised full concept and shared contracts.

Pass 3 reports 0 HIGH, 2 MEDIUM, and 0 LOW findings against the 439-line
concept and its shared contracts, including the new fixed-plan benchmark
requirement. Fixes align report expiry with automatic selection and separate
host report context from process-local probe sessions in the bench owner.
No findings are rejected. The count is not below pass 1, so pass 4 reviews
only the last fixes and shared contracts under the loop's convergence rule.

Pass 4 reports 1 HIGH, 0 MEDIUM, and 0 LOW findings against the 447-line
concept's last fixes and shared contracts. The fix replaces the old shell-string
`_exec` proposal in both NT-I7 references with the approved argv executor
contract. Unsupported adapters spawn nothing and retain the consumer's existing
path. No findings are rejected. Pass 5 checks this fix and shared contracts.


Pass 5 reports 0 HIGH, 0 MEDIUM, and 0 LOW findings against the 450-line
concept's executor fix and shared contracts, including benchmark integration.
The loop ends after five passes with no remaining findings. Concept v0.6 is
APPROVED; NT-CONCEPT-1 is complete. Approval does not authorize implementation,
approve DRAFT children, or prove runtime acceptance. The benchmark child
remains DRAFT with fixed-plan performance acceptance unverified.

Verification uses Linux, branch `dev`, base `7b5b0ea9d8d`, plus the concept,
index, registry status-reference, and bench edits. `git diff --check` and Python
document checks pass for local links and anchors, approval/status consistency,
one complete review task, four unverified benchmark criterion/evidence pairs,
and eleven proposed benchmark tests. The prior three-criterion bench draft
check does not cover NT-B-AC4; these document checks renew structure only.
No benchmark timing or runtime evidence exists. Baseline, focused tests, and
the full suite are skipped because no production code or tests change.
Skill and memory updates are skipped; tracked documents and history own the
review decisions and benchmark requirement.

## Changelog

- 2026-10-20: Apply the user-approved NT-F4 amendment: reject unsupported
  escapes and use reference styling for the whole diff. The styling child
  owns the allowlist; its implementation and acceptance remain unverified.

- 2026-10-19: Apply the approved NT-F7 repair: unclaimed hosts skip native
  descriptors and keep Python reference adapters. Claimed hosts retain PATH
  fallback. The registry spec owns containment and attempt diagnostics.

- 2026-10-18: v0.6. Review the full concept. Clarify PICKER screen ownership,
  selection eligibility, session-scoped demotion, interactive execution limits,
  conditional platform support, and the environment argv executor. Approve the
  concept after five review passes. Child specs retain adoption decisions;
  runtime acceptance remains unverified.

- 2026-10-18: v0.5. Apply user-approved NT-I2 clarification: isolate probes
  by execution session and permit explicit bench refresh to invalidate the
  cache. Align the probe lifecycle row. The concept remains DRAFT; this
  clarification does not approve other clauses or implementation.

- 2026-10-18: v0.4. Add the requested tool candidates and seven adjacent
  alternatives with upstream sources. Distinguish mdless implementations,
  interactive tools, renderers, and converters. Record adoption evidence;
  retain existing capability and runtime decisions.

- 2026-10-18: v0.3. Keep Rich `Syntax` over `bat` on measured evidence;
  remove `SYNTAX_STYLE`. Use `fzf` without a Python matcher (degraded
  filter, NT-I5). Drop alpha (NT-I11). Settle the `native_tools` settings
  section.

- 2026-10-18: v0.2. Apply user decisions: environment plane in scope, pin
  manifest and installer (NT-I8, NT-I10), base16 with alpha (NT-I11), `fzf`
  matching as reference, `DiffRenderer` kept with `delta` line colors.
  Remove superseded decisions.
- 2026-10-18: v0.1. First draft.
