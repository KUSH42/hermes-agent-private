# Web renderer implementation plan

The approved [web renderer concept](web-renderers-concept.md) has an approved
realization plan and four approved change specs. The specs estimate 52 test
functions. WR-I, WR-S, and WR-E now have implementations and automated
evidence. Integration remains pending. Both semantic renderers stay outside
registry dispatch until WR-L.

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
The concept remains APPROVED; full renderer acceptance remains unverified.
