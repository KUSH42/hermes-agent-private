# Web renderer implementation plan

The approved [web renderer concept](web-renderers-concept.md) has an approved
realization plan and four approved change specs. The specs estimate 52 test
functions. WR-I, WR-S, and WR-E now have implementations and automated
evidence. WR-L has a verified implementation and partial physical acceptance.
Both semantic renderers participate in completion dispatch. The six recorded
regressions are fixed. The icon-declaration regression is fixed. Mounted
hover checks pass, and Kitty hover is user-confirmed after the border fix.
Physical acceptance remains partial.

The local specs follow [the project spec workflow](spec-workflow.md).
They live in `~/.hermes/`, outside the repository. The links require the
standard `~/.hermes/hermes-agent` checkout layout.

| Document | Scope | Status |
| --- | --- | --- |
| [Realization plan](../../2026-10-13-web-renderers-plan.md) | Dependencies, ownership, verification, and rollback | APPROVED |
| [Interpretation](../../2026-10-13-web-renderers-interpretation-spec.md) | Complete payloads, malformed data, literal text, and URL safety | APPROVED |
| [Search](../../2026-10-13-web-renderers-search-spec.md) | Source groups, full snippets, and entry-aware priority clamping | APPROVED |
| [Extraction](../../2026-10-13-web-renderers-extraction-spec.md) | Page sections, content, errors, and identity-preserving truncation | APPROVED |
| [Integration](../../2026-10-13-web-renderers-integration-spec.md) | Completion, overrides, summaries, actions, and acceptance evidence | APPROVED |

The source headers record approval after six review passes. The repository
index previously retained draft metadata. Source headers own lifecycle status.

WR-I evidence is recorded in the
[interpretation report](reports/2026-10-13-web-renderers-interpretation.md).
WR-S evidence is recorded in the
[search report](reports/2026-10-13-web-renderers-search.md).
WR-E evidence is recorded in the
[extraction report](reports/2026-10-13-web-renderers-extraction.md).
WR-L evidence is recorded in the
[integration checkpoint](reports/2026-10-13-web-renderers-integration.md).
All 32 integration cases pass. Unchanged source reproduces the seven
added-target failures. Latest verification reports 22 baseline failures,
1,083 passes, and no new failures. The terminal harness now sends body copy
through Textual's clipboard channel. Search clipboard receipt is
user-confirmed in Kitty; extraction receipt remains unverified.
The concept remains APPROVED; full renderer acceptance remains partial.

## Integration checkpoint

The integration commit includes completion dispatch, literal streaming,
authoritative raw input, overrides, summaries, copy actions, archive
integration, the terminal harness, tests, captures, and TUI skill updates.
The icon fix is committed as `dfb6310f377`. The hover fix is committed as
`1de1773f97e`. The final bounded verification passes 1,083 tests and retains
22 baseline failures, with no new failures. All 32 integration cases pass.
The integration report owns the commands, failure comparison, and evidence.

The source specs remain APPROVED until code and tests merge. Implementation
is complete; terminal acceptance remains partial. The integration work is
committed as `14e33f476df`. No concept change or push occurs.

## Remaining acceptance checks

The user deferred these physical checks on 2026-10-13. Complete them before
recording full renderer acceptance.

1. Verify extraction body clipboard receipt in Kitty.
2. Verify both fixtures with the contrasting skin in a physical terminal.
3. Record the scrolling fixture, Kitty version, and `$TERM`.
4. Record the completed checks in the integration report and update the
   source spec lifecycle fields when their gates complete.
