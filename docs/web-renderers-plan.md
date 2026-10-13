# Web renderer implementation drafts

The approved [web renderer concept](web-renderers-concept.md) has a draft
realization plan and four change specs. The drafts propose 51 test functions.
Implementation and acceptance remain unverified. No review loop has run on
these implementation drafts.

The local specs follow [the project spec workflow](spec-workflow.md).
They live in `~/.hermes/`, outside the repository. The links require the
standard `~/.hermes/hermes-agent` checkout layout.

| Document | Scope | Status |
| --- | --- | --- |
| [Realization plan](../../2026-10-13-web-renderers-plan.md) | Dependencies, ownership, verification, and rollback | DRAFT |
| [Interpretation](../../2026-10-13-web-renderers-interpretation-spec.md) | Complete payloads, malformed data, literal text, and URL safety | DRAFT |
| [Search](../../2026-10-13-web-renderers-search-spec.md) | Source groups, full snippets, and entry-aware priority clamping | DRAFT |
| [Extraction](../../2026-10-13-web-renderers-extraction-spec.md) | Page sections, content, errors, and identity-preserving truncation | DRAFT |
| [Integration](../../2026-10-13-web-renderers-integration-spec.md) | Completion, overrides, summaries, actions, and acceptance evidence | DRAFT |

Review the specs before implementation. The concept remains APPROVED with
implementation not started and acceptance unverified.
