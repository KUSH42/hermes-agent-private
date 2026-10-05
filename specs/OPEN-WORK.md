# Open development work

This register records incomplete work. Owning specs define behavior, and dated
reports record evidence. Entries here do not authorize implementation.
Use [INDEX.md](INDEX.md) to find current owners.

## Textual source and contract adoption

Textual is the primary UI under the root instructions and the user's
2026-10-05 correction. This checkout has no tracked `hermes_cli/tui/`,
`tests/tui/`, or historical `latestspec/` contracts at the comparison revision.
The other Hermes checkout contains those paths. `hermes_cli/` exists here,
but `main_tui_launch.py` launches Node and `cli_tui_runtime_mixin.py` uses
`prompt_toolkit`; neither is the Textual app. Existing upstream Ink code
cannot supply Textual acceptance evidence. The user-supplied launcher under
`~/Untitled Folder/hermes-agent/` also builds Node arguments. The comparison
report records that source check.

A separate implementation task must select the Textual source revision,
check compatibility with this checkout, and review the relevant contracts.
Adopt at most three primary contracts in the first batch. Read at most two
immediate dependency specs. Follow the bounded-adoption section in the
workflow. Preserve other specs without template conversion. Record selected
contracts with their original provenance and evidence. Do not bulk-copy
historical approval or changelog claims.

Completion evidence must include the selected revision, available Textual
source and tests, affected entry points, and mounted-widget and terminal
results required by the adopted contracts. Source restoration, contract
migration, and runtime Textual acceptance remain unverified.

## Acceptance backlog

No feature acceptance was executed during workflow maintenance. Add future
entries by spec link and requirement or criterion ID. State the missing
check, environment, and closure evidence. Keep completed execution history
in reports rather than extending this register into a changelog.
