# Disposition table: 29 upstream gap commits

Date: 2026-10-11. HEAD `b01518a47ee`. Branch `feat/textual-migration`.
Owner of the candidate list: `2026-10-10-upstream-gap-handover.md`.
Owner of recovery rows: `2026-10-11-code-recovery-ledger.md`. This table feeds it.

## Method

1. Take the upstream test files that the 29 commits touch, at upstream ref
   `edb2d910577`.
2. Run them against `HEAD` code in a scratch worktree (no change to the main tree).
   Command: `pytest -n0 --continue-on-collection-errors` on 17 test files.
3. Result: 393 passed, 42 failed, 1 collection error. Log:
   `$CLAUDE_JOB_DIR/tmp/gap-tests.log` (deleted with the job; the failure names
   are copied below).
4. A line-presence scan overstates loss. `HEAD` holds `_SLACK_RESERVED_COMMANDS`
   in another form, for example. Use a failing upstream test as the evidence of
   a behavior gap. A commit with no upstream test stays `unresolved` until a
   reader compares behavior.

Dispositions: already present, gap confirmed, moot (candidate), unresolved.
"Moot (candidate)" means the code path is classic prompt_toolkit CLI. Nobody has
yet shown that the Textual path does not need the behavior.

## Messaging menus: `hermes_cli/commands.py`

| Commit | Behavior | Disposition | Evidence |
|---|---|---|---|
| `a717199bbf` | Slack reserved names excluded | already present | `_SLACK_RESERVED_COMMANDS` at commands.py:1131; no failing test |
| `e2cea6eeba` | external_dirs skills in menus | already present | no failing test |
| `8825e9044c` | Discord /skill autocomplete, caps | already present | no failing test |
| `5eac6084bc` | warn on 32-char clamp collision | **gap confirmed** | `test_clamp_collision_emits_warning_naming_both_skills`, `..._with_reserved_name_emits_distinct_warning` fail |
| `5d5b8912be` | `cmd_key` kept through clamp | **gap confirmed** (same file, same two failures) | same |
| `c4c0e5abc2` | clamp refactor | unresolved | no upstream test; read with `5eac6084bc` |
| `86e64c1d3b` | hide required-arg commands from Telegram | **gap confirmed** (superseded by `9b2488af2a`) | see next row |
| `9b2488af2a` | include arg-taking commands in Telegram menu | **gap confirmed** | `test_includes_builtin_commands_with_required_args`: `background` missing |
| `bc961c13f3` | kanban slash subcommands match parser | already present | `test_kanban_cli.py` passes |
| `99faac212e` | no trailing space in picker completions | unresolved | no upstream test |

Extra failures in `test_commands.py`, not tied to one of the 29 commits:

- `TestSlackNativeSlashes::test_includes_aliases_as_first_class_slashes`:
  alias `q` is missing from Slack slashes. Cause not read.
- `TestGatewayKnownCommands::test_includes_gateway_commands`: `/history` is a
  fork command that is not in `GATEWAY_KNOWN_COMMANDS`. This is fork drift, not
  upstream loss. Decide whether `/history` is `cli_only`.

## Non-UI code

| Commit | Behavior | Disposition | Evidence |
|---|---|---|---|
| `4aec25bc44` | Windows msys paths; one-time cwd and tirith warnings | **gap confirmed** (local.py); tirith partly present | `test_local_env_windows_msys.py` import error: `_msys_to_windows_path` missing; `_warn_once` exists in `tirith_security.py:113` |
| `ebf2ea584a` | `docker_extra_args`, `display.timestamps` | partly present | config key at `hermes_cli/config.py:669` and `:1066`; `docker.py:480` reads it; 4 `terminal_tool.py` lines unread |
| `5b6d413476` | surface title errors from `/new <name>` | **gap confirmed** (CLI); gateway unresolved | `HermesCLI.new_session()` has no `title` argument (`test_cli_new_session.py`, 2 failures); `test_new_command_in_help_output` fails |
| `5f234d4057` | skin YAML hardening for bad section types | **gap confirmed** | `test_load_user_skin_invalid_section_types_fall_back_to_defaults`: `ValueError: dictionary update sequence element #0 has length 3` |

## Banner

| Commit | Behavior | Disposition | Evidence |
|---|---|---|---|
| `6051fba9dc` | title links to latest release | gap confirmed in `banner.py` | `get_latest_release_tag` missing; 2 banner tests fail |
| `9fc9c15b4a` | correct update status on nix | unresolved | no upstream test; nix files are out of scope |
| `384ec9684e` | PyPI update check | gap confirmed in `banner.py` | `check_via_pypi`, `_version_tuple` missing; 4 tests fail |
| `b6e07417c5` | YOLO warning in banner and status bar | unresolved | no test; Textual app has its own YOLO state (`tui/app.py:410`, `:1666`) |

Open question for the banner group (user said 2026-10-11 they do not know what it
means): the banner is the startup header. Upstream made its title a link to the
latest GitHub release (`6051fba9dc`) and added an "update available" check
against PyPI (`384ec9684e`). **User decision 2026-10-11: skip both unless low effort and worth it.** Mark `6051fba9dc`, `384ec9684e`, `9fc9c15b4a` as intentionally excluded. Earlier recommendation: the fork does not
publish to PyPI and is a hard fork, so mark `6051fba9dc`, `384ec9684e`, and
`9fc9c15b4a` as intentionally excluded unless the user asks for update checks.
Do not recover them until the user answers. Explain the question in these words.

## Skin

| Commit | Behavior | Disposition | Evidence |
|---|---|---|---|
| `c323217188` | status bar skin-aware (prompt_toolkit) | moot (candidate) | `test_handle_skin_command_refreshes_live_tui` fails; `_BUILTIN_SKINS` was removed on purpose (skin_engine.py:721) |
| `6b09df39be` | macOS copy, theme polish (Ink part) | moot (Ink); skin part unresolved | 10 lines in `skin_engine.py` not compared |
| `50158a60f9` | charizard completion-menu contrast | unresolved | `test_charizard_skin_has_dark_ember_completion_menu` fails on colors |

13 more skin tests fail, mostly `'hermes' == 'default'`. The fork names its default
skin `hermes`. **User decision 2026-10-11: the default skin must be `hermes`.**
Do not rename it. Rewrite those tests to expect `hermes`, in a separate test-repair
commit, not in a recovery commit.

## Classic CLI: `cli.py`

| Commit | Disposition | Evidence |
|---|---|---|
| `76074d9ee6`, `e2b2d48610` | moot (candidate) | `test_cli_force_redraw.py` (4 failures), `test_resume_display.py` (1): prompt_toolkit redraw state |
| `054f568578` | unresolved | `test_destructive_slash_confirm.py` (9 failures): `_normalize_slash_confirm_choice` missing. Check whether the Textual app confirms destructive slash commands. |
| `eabd8c1fd1`, `cc9e788c14`, `1ccd063786`, `7696ddc59e` | moot (candidate) | no upstream test |
| `edbbc96b55` | already present | `test_process_loop_event_loop_warning.py` passes |

## Totals

- Already present: 6 (`a717199bbf`, `e2cea6eeba`, `8825e9044c`, `bc961c13f3`,
  `edbbc96b55`; `ebf2ea584a` partly).
- Gap confirmed by a failing upstream test: `5eac6084bc`, `5d5b8912be`,
  `86e64c1d3b`, `9b2488af2a`, `4aec25bc44`, `5b6d413476`, `5f234d4057`,
  `6051fba9dc`, `384ec9684e`.
- Unresolved: `c4c0e5abc2`, `99faac212e`, `9fc9c15b4a`, `b6e07417c5`,
  `6b09df39be`, `50158a60f9`, `054f568578`.
- Moot (candidate): `c323217188`, `76074d9ee6`, `e2b2d48610`, `eabd8c1fd1`,
  `cc9e788c14`, `1ccd063786`, `7696ddc59e`.

## Next actions

1. Recover `5f234d4057` (skin hardening) in its own commit.
2. Recover `4aec25bc44` (Windows msys paths) in its own commit.
3. Check the Textual path for destructive slash confirmation (`054f568578`).
4. Rewrite the 13 skin tests to expect the `hermes` default skin, in a separate
   test-repair commit.
5. Deferred (gateway out of scope, `AGENTS.md` commit `e09b3cf6ae6`): Discord
   clamp warnings, Telegram menu commits.

## User decision 2026-10-11 (scope)

Telegram is not in scope now. Defer `86e64c1d3b` and `9b2488af2a` (Telegram menu).
Defer the Discord clamp warnings (`5eac6084bc`, `5d5b8912be`) too; gateway support is out of scope per `AGENTS.md`. Put `5f234d4057` (skin hardening) and `4aec25bc44` (Windows
paths) first, in separate commits.
