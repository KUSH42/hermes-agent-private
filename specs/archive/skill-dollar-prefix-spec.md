# skill-dollar-prefix-spec

## Overview

This spec changes on-demand skill invocation from `/<skill-name>` to
`$<skill-name>`. Built-in slash commands stay on `/`. The goal is simple:
make operational commands and skill activation visually distinct at the point
of input.

Today, Hermes mixes two different concepts behind the same `/` prefix:

- built-in slash commands from `COMMAND_REGISTRY`, such as `/help`, `/model`,
  and `/skills`
- dynamic skill invocations discovered from `~/.hermes/skills/`, such as
  `/gif-search` and `/plan`

That overlap creates ambiguity in the CLI, gateway help, and user docs. The
TUI already treats `/` as built-in command syntax only, which makes the
cross-surface behavior inconsistent today. After this change, `/` means
"command handled by Hermes control flow," and `$` means "load a skill and
inject its instructions into the next agent turn."

## Goals

This change is about user-facing syntax and routing clarity. It does not
change how a loaded skill is turned into agent-visible prompt content.

- Keep built-in slash commands exactly where they are.
- Move all skill-backed entry points to `$<skill-name>`.
- Make `$plan` the canonical replacement for `/plan`.
- Preserve existing skill loading semantics once a skill has been resolved.
- Update autocomplete, help text, and messaging surfaces so they present
  skills as `$...`, not `/...`.

## Non-goals

This spec keeps the rest of the skill system intact.

- Do not change `SKILL.md` format or skill loading internals.
- Do not change the injected message format built by
  `agent/skill_commands.py`.
- Do not change `/skills`, which remains the management command for searching,
  installing, and inspecting skills.
- Do not add inline `$skill` expansion in the middle of arbitrary prose.
  Invocation remains a start-of-input feature.

## Current behavior

Hermes currently routes skills as dynamic slash commands.

In the CLI, `cli.py:process_command()` checks built-in commands first, then
quick commands, plugin commands, and finally `_skill_commands`, which maps
`/skill-name` to scanned skills from `agent/skill_commands.py`.

In the gateway, `gateway/run.py` resolves built-ins first, then quick
commands, plugin commands, and then skill slash commands via
`resolve_skill_command_key()`. Help output and `/commands` also render skills
as slash commands.

In the TUI, slash autocomplete is driven from `HermesInput._slash_commands`
and `detect_context()` in `hermes_cli/tui/completion_context.py`, which only
recognizes `/...` as a command trigger. The current TUI command list is fed
from `COMMAND_REGISTRY`, not from scanned skills, so TUI behavior already
differs from the CLI and gateway.

## Proposed behavior

After this change, Hermes treats command and skill prefixes as separate input
languages.

### User syntax

Built-in commands keep the slash prefix:

- `/help`
- `/model`
- `/skills`

Skill invocations use the dollar prefix:

- `$plan Design a migration rollout`
- `$gif-search find a loading spinner gif`
- `$github-pr-workflow review unresolved comments`

### Parsing rule

Hermes only treats `$<skill-name>` as a skill invocation when the first
non-whitespace token in the input starts with `$`. This matches the current
start-of-input behavior for slash commands and avoids accidental expansion in
normal prose.

Examples:

- `$plan refactor auth` -> invoke the `plan` skill
- `   $plan refactor auth` -> invoke the `plan` skill
- `Please use $plan for this` -> plain user text, not a client-side skill
  dispatch

### Resolution model

Resolution order stays structurally the same, but the namespace boundary
changes:

1. Parse `/...` as built-in command, quick command alias, or plugin command.
2. Parse `$...` as skill invocation.
3. Treat everything else as normal user text.

There is no fallback from unknown `$skill` to the LLM as raw text. Hermes must
return an explicit unknown-skill message, mirroring the current gateway
behavior for unknown slash commands.

### Ingress rule

This change must be implemented at message ingress, not only inside existing
slash-command dispatch helpers.

`process_command()` in `cli.py` is slash-specific by contract. The TUI also
has slash-specific interception in `_handle_tui_command()`. `$skill` must be
recognized before normal user text is sent to the agent, in each surface's
ordinary submit path:

- interactive CLI input loop
- TUI submit path
- gateway raw-message ingress

Do not try to force `$skill` through slash-command-only helpers.

## Scope by surface

This spec affects every place where Hermes currently presents or consumes
dynamic skill commands.

### CLI

The CLI must stop treating skills as slash commands and start treating them as
dollar-prefixed directives.

- Remove skill matching from the slash-command fallback path in
  `cli.py:process_command()`.
- Add a dedicated `$skill` dispatch path in the normal input-submit flow, not
  in `process_command()` alone.
- Change plan-mode entry from `/plan` to `$plan`.
- Keep `/skills` unchanged.
- Update help output so dynamic skills are listed as `$skill-name`.

### TUI

The TUI must autocomplete slash commands and skills as separate trigger types.

- Keep `/` autocomplete for built-in commands only.
- Add `$` autocomplete for installed skills.
- Show skill candidates in the same overlay machinery, but render them with
  `$` in the candidate display and accepted text.
- Keep `Enter` semantics unchanged. `Tab` accepts the highlighted candidate.
- Keep skill invocation start-of-input only, matching current slash-command
  trigger behavior.

### Messaging gateway

Messaging platforms must stop advertising skills as slash commands and instead
accept literal `$skill ...` messages from users.

- `/help` and `/commands` must render skills as `$skill-name`.
- Built-in slash commands remain available in Telegram, Discord, Slack, and
  other gateway platforms.
- Dynamic skill registration for platform slash-command menus must be removed.
  Telegram and Discord command menus cannot expose `$` entries because those
  surfaces are slash-only.
- Incoming messages whose first token is `$skill-name` must resolve through the
  same skill-loading path currently used for `/skill-name`.

### Documentation

User-facing docs must describe skills as `$`-prefixed invocations and reserve
the phrase "slash command" for built-in commands only.

## Detailed requirements

These requirements define the migration target precisely.

### Skill key format

Internal skill discovery may keep the current slug normalization rules. The
user-facing syntax must become `$<slug>` instead of `/<slug>`, but this does
not require every internal map or helper to switch prefixes immediately.

- `scan_skill_commands()` may keep an internal canonical key if that reduces
  churn, but all user-facing rendering must show `$skill-name`.
- `resolve_skill_command_key()` must resolve from user input beginning with
  `$`, not `/`, and it may normalize into whatever internal canonical form the
  implementation keeps.
- Hyphen normalization rules stay unchanged.
- Telegram underscore compatibility logic is no longer required for active
  skill invocation once skills stop being platform slash commands.

### Plan mode

`plan` is a bundled skill-backed mode and must move with the rest of the skill
surface.

- `$plan` becomes canonical everywhere.
- `/plan` enters compatibility mode during rollout, then is removed.
- `build_plan_path()` and the runtime note behavior stay unchanged.
- Any docs that currently call `plan` a slash command must be updated.

### Help and listing output

Command and skill lists must present the new distinction consistently.

- CLI help shows slash commands under `/...`.
- CLI help shows skills under `$...`.
- Gateway `/help` and `/commands` show skills under `$...`.
- Docs must stop saying "dynamic slash commands" for skills.

### Autocomplete and suggestion text

The TUI and any prompt-toolkit completion path must align with the new syntax.

- Slash completion source becomes built-ins plus aliases only.
- Skill completion source becomes installed skills only.
- Unknown `$skill` feedback must say "Unknown skill," not "Unknown command."
- Prefix matching policy for slash commands stays unchanged.
- Skill completion can keep current exact-prefix plus fuzzy-ranking behavior.

### Unknown-input behavior

Unknown command and unknown skill handling must stay distinct.

- Unknown `/command` keeps the current command-oriented error path.
- Unknown `$skill` returns an unknown-skill error path with install or
  enablement guidance when Hermes can identify a known-but-disabled skill.
- Bare prose containing `$name` mid-sentence must not trigger either path.

## Compatibility and rollout

This syntax change is user-visible, so Hermes needs one compatibility phase.

### Phase 1

Phase 1 introduces `$skill` as the preferred form while keeping legacy
`/skill` support with an explicit migration notice.

- `$skill` works everywhere skills currently work.
- `/skill` still works in the CLI and gateway.
- When Hermes sees `/skill`, it executes the skill and returns a short notice:
  "Skill invocations moved to `$skill`. `/skill` is deprecated."
- Help text and docs only advertise `$skill`.
- Platform command menus stop registering dynamic skills immediately.

### Phase 2

Phase 2 removes legacy slash-based skill invocation.

- `/skill` becomes an unknown command unless a built-in slash command owns that
  name.
- `$plan` remains the only supported plan-mode shorthand.
- All "dynamic slash command" wording is removed from docs and release notes.

## Implementation touchpoints

This spec maps to concrete files in the current codebase.

- `agent/skill_commands.py`
  Update resolution and rendering helpers so user-facing skill activation uses
  `$`, without forcing a broader internal-key rewrite unless needed.
- `cli.py`
  Move skill dispatch out of slash-command handling and into the normal
  input-submit path for `$skill`.
- `gateway/run.py`
  Parse `$skill` at raw-message ingress, update help text, and split
  unknown-skill handling from unknown-command handling.
- `hermes_cli/commands.py`
  Remove dynamic skills from platform slash-command collection logic and
  command-menu generation, including Telegram and Discord skill menu helpers.
- `hermes_cli/tui/completion_context.py`
  Add a `DOLLAR_SKILL` trigger alongside slash-command detection.
- `hermes_cli/tui/input_widget.py`
  Split slash-command completion data from skill completion data.
- `hermes_cli/tui/app.py`
  Populate separate built-in command and skill candidate lists, and route
  submitted `$skill` input through the skill activation path before ordinary
  agent send.
- `website/docs/reference/slash-commands.md`
  Rewrite skill sections to use `$skill`, not `/<skill-name>`.
- `website/docs/user-guide/features/skills.md`
  Rewrite examples, especially `/plan`.
- `website/docs/user-guide/messaging/index.md`
  Explain that slash menus cover built-in commands, while skills are invoked by
  sending `$skill ...` as normal message text.

## Risks

This change improves clarity, but it removes a convenience path from some
messaging platforms.

- Telegram and Discord users lose skill entries in slash-command menus.
- Existing docs, screenshots, tutorials, and habits use `/plan` and
  `/<skill-name>`.
- Unknown-command and unknown-skill error messaging can become confusing if the
  routing boundary is not explicit.
- TUI autocomplete must avoid mixing `$skill` suggestions into `/command`
  completion results.

## Acceptance criteria

This spec is complete when every surface reflects the new namespace split.

- `/` invokes built-in commands only.
- `$` invokes installed skills only.
- `$plan` works anywhere `/plan` worked before.
- TUI autocomplete distinguishes `/commands` from `$skills`.
- Gateway help and command listings show skills with `$`.
- Telegram and Discord menus list built-in slash commands only.
- Docs no longer describe installed skills as slash commands.
