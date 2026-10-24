# Codex fork — Self-hosted backend compatibility Spec

**Status:** APPROVED
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `main` of the new repository (index D1)
**Source revision:** upstream `rust-v0.164.0` (`6aaac694803`); line numbers below are at that tag
**Concept owners:** none; provider capability flags are owned by this spec
**Addresses:** [Codex fork index](2026-10-24-codex-fork-index.md); ACE "Known confounds" in [the eval plan](2026-10-24-agent-cli-eval-plan.md#known-confounds)
**Test file:** `codex-rs/core/src/client_tests.rs`, `codex-rs/tools/src/tool_spec_tests.rs`, `codex-rs/model-provider-info/src/model_provider_info_tests.rs`
**Estimated tests:** 16

---

## Summary

Codex needs the agent CLI comparison relay to work with llama.cpp and a
Qwen-family model: the relay joins Codex's leading developer messages, and
llama.cpp silently drops Codex's namespace tools, so the model never sees
the sub-agent tools. Codex also sends telemetry by default. This spec moves
both request fixes into Codex behind provider capability flags, and turns
network telemetry off by default, so the fork works against a self-hosted
server without a relay.

## Scope and owners

In scope: the Responses request built in `codex-rs/core/src/client.rs`,
the tool JSON in `codex-rs/tools/src/tool_spec.rs`, the provider capability
struct in `codex-rs/model-provider-info/src/capabilities.rs`, and telemetry
defaults in `codex-rs/config/src/types.rs` and
`codex-rs/core/src/otel_init.rs`. Each changed upstream file gets a row in
the `FORK.md` change table (CXF-R2).

Excluded:
- A chat-completions wire API. Upstream removed it
  (`model-provider-info/src/lib.rs`: `"chat"` gives
  `CHAT_WIRE_API_REMOVED_ERROR`), and llama.cpp b11804 serves the Responses
  API that ACE-4 to ACE-7 used. Restoring it adds code that no measured
  server needs.
- Model metadata for the served model. The existing
  `model_context_window` setting covers the context size.
- Changes to the relay. It stays in `eval/` (CXF-R6) for the unmodified
  npm build. Its `merge_leading_developer()` is a second copy of the
  CXF-B1 rule; the copy is needed because the relay must serve upstream
  builds. CXF-B1-AC3 compares the two.

Depends on CXF-R1, CXF-R6 (`EVAL_CODEX_BIN`), and CXF-R7 (baseline).

CXF-R6 also owns exact test-config injection and direct-server wiring.
CXF-R6-AC6 permits the baseline server failure; CXF-B2-AC2 owns the
direct-server PASS after the fixes. Each acceptance run records the
effective config and binary revision before
launch. Direct-server mode starts no relay; relay runs remain measurement
checks and do not prove compatibility without the relay.

---

## CXF-B1 — Leading developer messages break Qwen chat templates

### Problem

Codex 0.162.1 sent two leading `developer` messages (eval plan "Known
confounds"). llama.cpp maps each to a system message, and the Qwen chat
template rejects the second with HTTP 500 ("System message must be at the
beginning."). The relay function `merge_leading_developer()` in
`scripts/agent-cli-eval/backend_relay.py` (line 38) joins them. Codex
builds the request input in `build_responses_request()`
(`core/src/client.rs` line 979) and creates the request at line 1112.
Whether 0.164.0 still sends two leading developer messages is not checked;
CXF-B1-T1 reproduces it on the baseline.

### Fix

1. Add `merge_leading_system_messages: Option<bool>` to
   `ModelProviderCapabilities` (`model-provider-info/src/capabilities.rs`
   line 13). `None` and `false` keep the upstream behavior.
2. In `build_responses_request()`, before line 1112, when the flag is
   `true`: find the leading run of `ResponseItem::Message` items whose role
   is `developer` or `system`. If the run has 2 or more items, replace it
   with one `developer` message whose single `input_text` part is the text
   of each item, in order, joined with `"\n\n"`. Text of an item is the
   concatenation of its text content parts. This is the relay rule.
3. Leave persisted history unchanged; change only the request copy, as the
   existing code at line 990 does for `ConfigurationUpdate`.

### Behavior table

| Flag | Leading items | Request input starts with |
| --- | --- | --- |
| unset or `false` | any | unchanged |
| `true` | 0 or 1 developer/system message | unchanged |
| `true` | developer "A", developer "B", user "U" | developer "A\n\nB", user "U" |
| `true` | system "A", developer "B", user "U", developer "C" | developer "A\n\nB", user "U", developer "C" (only the leading run) |

### Acceptance criteria

- **CXF-B1-AC1:** Precondition: Runpod llama.cpp b11804 with the ACE model;
  fork build with `merge_leading_system_messages = true` in the provider
  config supplied through `EVAL_CODEX_CONFIG` (CXF-R6-AC5). Action:
  `smoke.sh codex` with `EVAL_CODEX_BIN` on the relay route. Result: PASS, and
  every `/responses` body in `requests.jsonl` has at most one leading
  developer or system message (the relay logs the body before its own
  merge). Failure: an HTTP 500 or a body with two leading messages.
- **CXF-B1-AC2:** Same setup with the flag unset. Result: the request
  bodies match the baseline from CXF-R7 (two leading messages if CXF-B1-T1
  reproduced them). Reproduce the server rejection in direct mode before
  the change; the relay's merge cannot reproduce that rejection.
- **CXF-B1-AC3:** Action: run the relay's `merge_leading_developer()` and
  the fork function on the same 4 inputs from the behavior table. Result:
  equal message text. Verification: `eval/` script output in the evidence
  table.

### Tests (5)

- `merge_flag_unset_keeps_input` — unset flag leaves two leading developer items; upstream behavior must not change for OpenAI providers.
- `merge_joins_leading_run` — two developer items become one with `"A\n\nB"`; the Qwen template accepts only one leading system message.
- `merge_keeps_later_developer_items` — a developer item after a user item stays separate; only the leading run is merged, as in the relay.
- `merge_single_item_unchanged` — one leading item stays byte-identical; avoids changing prompt cache keys.
- `capability_parses_from_toml` — `capabilities.merge_leading_system_messages = true` parses; the flag must be settable from `config.toml`.

---

## CXF-B2 — Namespace tools are dropped by llama.cpp

### Problem

Codex sends the sub-agent tools as one tool of type `namespace`
(`multi_agent_v1`, `MULTI_AGENT_V1_NAMESPACE` in
`core/src/tools/handlers/multi_agents_spec.rs` line 14; 2093 tokens in
ACE-3). llama.cpp b11804 drops tools of that type without an error, so the
model never sees them (eval plan "Known confounds"). The tool JSON comes
from `create_tools_raw_json_for_responses_api()` at `core/src/client.rs`
line 1029. A model call comes back as `ResponseItem::FunctionCall` with
`name` and `namespace` fields (`protocol/src/models.rs` line 1124).

### Fix

1. Add `namespace_tools: Option<bool>` to `ModelProviderCapabilities`.
   `None` and `true` keep the upstream behavior.
2. When the flag is `false`, build the tools with a new function
   `create_tools_json_flat()` in `tools/src/tool_spec.rs`: each tool inside
   a `ToolSpec::Namespace` becomes a top-level tool named
   `<namespace>__<tool name>`; its description starts with the namespace
   description. Other tools are unchanged. The function also returns a
   lookup table from flat name to `(namespace, name)`.
3. If two flat names collide, or a flat name collides with an existing
   top-level tool, return an error that names both tools. Do not rename
   silently.
4. In the stream handling of `core/src/client.rs` (`OutputItemDone` at line
   2591, and the matching `OutputItemAdded` event), map a `FunctionCall`
   whose `name` is in the lookup table back to its `namespace` and `name`
   before dispatch. Use the table, not a string split, because names such
   as `mcp__codex_apps__gmail` already contain `__`.
5. In request input, write each history `FunctionCall` that has a namespace
   with its flat name, so the model sees the names it was given.

### Behavior table

| Flag | Tool in prompt | Sent to server | Model calls | Dispatched as |
| --- | --- | --- | --- | --- |
| unset or `true` | namespace `ns` with tool `t` | `type: namespace` | `t` with `namespace: ns` | `ns`/`t` (upstream) |
| `false` | namespace `ns` with tool `t` | function `ns__t` | `ns__t` | `ns`/`t` |
| `false` | function `f` | function `f` | `f` | `f` |
| `false` | `ns__t` from flattening and an existing function `ns__t` | request fails | — | error names both tools |

### Acceptance criteria

- **CXF-B2-AC1:** Precondition: as CXF-B1-AC1, plus
  `namespace_tools = false`. Action: `smoke.sh codex`. Result: no
  `/responses` body has a tool of type `namespace`; every tool of
  `multi_agent_v1` appears as a function named `multi_agent_v1__<name>`.
- **CXF-B2-AC2:** Action: a `codex exec` prompt that asks the agent to use
  a sub-agent to write `sub.txt` with `ok`. Supply the config with both
  capability flags and `EVAL_CODEX_DIRECT=1`; verify the effective config
  and the absence of a relay process (CXF-R6-AC5, AC6). Result: the smoke
  task passes against the real server without a relay, the session rollout under
  `$CODEX_HOME/sessions/` records a sub-agent tool call with namespace
  `multi_agent_v1`, and `sub.txt` contains `ok`. Failure: no sub-agent call
  or an "unknown tool" error. The model may choose not to call the tool;
  run the prompt 3 times and record each result. At least one real
  sub-agent call must complete; zero calls leave this criterion unverified.
  Unit tests for mapping and dispatch must pass independently of model choice.
- **CXF-B2-AC3:** Action: `bench.sh codex` with `EVAL_ROUNDS=3` and all 8
  tasks. Result: every task passes in at least as many rounds as in the
  CXF-R7 baseline. Record summed prompt tokens, first-request prompt
  tokens, request counts, and delegation calls separately. Failure: a
  pass-count drop. On 2026-10-24 the user approved keeping this pass-count
  gate, recording tokens separately, and setting a token budget after the
  new baseline. Extra delegation changes request counts, so tool-definition
  size alone cannot bound summed tokens. This criterion claims no token gain.

### Tests (6)

- `flat_tools_unset_flag_keeps_namespace` — upstream output unchanged; protects OpenAI providers.
- `flat_tools_expands_namespace` — `ns` with `t` gives function `ns__t`; llama.cpp only keeps function tools.
- `flat_tools_collision_errors` — a collision returns an error naming both tools; a silent rename would dispatch the wrong tool.
- `flat_call_maps_back_by_table` — `ns__t` maps to `ns`/`t`; dispatch needs the namespace.
- `flat_call_with_double_underscore_name` — `mcp__codex_apps__gmail__send` maps by table, not split; MCP names contain `__`.
- `flat_history_uses_flat_names` — a history call with a namespace is sent with the flat name; the model must see consistent names.

---

## CXF-B3 — Network telemetry is on by default

### Problem

The comparison had to turn off Codex network features in `config.toml`
(`scripts/agent-cli-eval/run.sh` lines 76–102): update check, analytics,
feedback, and OTel exporters. At `rust-v0.164.0`, `OtelConfig::default()`
sets `metrics_exporter: OtelExporterKind::Statsig`
(`config/src/types.rs` line 681), and analytics falls back to
`default_analytics_enabled` (`core/src/otel_init.rs` lines 73–74). A fork
user without that config sends telemetry to OpenAI-run services, which the
product direction rejects (`docs/product-vision.md` decision 4 and
priority 5: show where repository content goes).

### Fix

1. `config/src/types.rs` line 681: default `metrics_exporter` to
   `OtelExporterKind::None`.
2. Pass `false` as `default_analytics_enabled` at every call site; at the
   tag these include `cli/src/migrate_rollouts.rs` line 63 (`true`) and
   the `app-server/src/lib.rs` callers. `core/src/session/session.rs`
   line 1672 enables the analytics events client unless
   `analytics_enabled == Some(false)`; change it to enable only on
   `Some(true)`.
3. Default `feedback.enabled` and `check_for_update_on_startup` to `false`.
   CXF-B3-T1 finds their default sites first; this spec does not cite their
   lines yet.
4. An explicit `true` in `config.toml` keeps working.
5. Default built-in `web_search` to `"disabled"` (user decision,
   2026-10-24). Keep explicit search modes available where the provider and
   runtime support them. Exa and Firecrawl remain explicit tool choices;
   this spec installs neither service and adds no self-hosted deployment.

### Behavior table

| Setting | Not in config | Explicit opt-in |
| --- | --- | --- |
| `analytics.enabled` | off | on |
| `otel.metrics_exporter` | `none` | the configured exporter |
| `feedback.enabled` | off | on |
| `check_for_update_on_startup` | off | on |
| `web_search` | `disabled` | the configured search mode, where supported |

### Acceptance criteria

- **CXF-B3-AC1:** Precondition: a `config.toml` with only the model
  and provider settings, including B1/B2 flags where required, but no
  analytics, feedback, OTel, update-check, or web-search settings. Supply it
  through `EVAL_CODEX_CONFIG`; verify those settings remain absent. Set
  `EVAL_CODEX_DIRECT=1`. Before launch, record the configured server's
  resolved addresses and port, and the configured DNS resolver addresses
  and port. Action: `smoke.sh codex` with `EVAL_CODEX_BIN`; `strace -f`
  records every `connect()` without a relay process. Result: PASS and only
  the recorded server and resolver destinations. Failure: any other
  network destination or an explicit telemetry-off setting masking a default.
- **CXF-B3-AC2:** Action: the same with `[analytics] enabled = true`.
  Supply a separate exact config and verify explicit opt-in before launch.
  Result: the analytics client reports enabled (log line or a connection
  attempt); explicit opt-in still works.

### Tests (5)

- `otel_default_metrics_exporter_is_none` — default config exports no metrics; telemetry must be opt-in.
- `analytics_default_disabled` — no `[analytics]` table gives disabled; same reason.
- `analytics_explicit_true_enabled` — explicit opt-in keeps working; users who want telemetry can turn it on.
- `web_search_default_disabled_avoids_hosted_queries` — an absent setting resolves to disabled; choosing a model provider must not opt the user into a search service.
- `web_search_explicit_mode_is_preserved` — an explicit supported mode remains selected; users retain control over search.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CXF-B1-T1 | CXF-B1-AC2 | CXF-R7-T1 | Reproduce two leading developer messages and the direct-server rejection on the baseline build. | blocked | Relay request log plus direct-run failure evidence. | Blocked on CXF-R7. If not reproduced, ask the user whether CXF-B1 stays. |
| CXF-B1-T2 | CXF-B1-AC1, AC3 | CXF-B1-T1 | Capability flag and merge. | pending | 5 tests, then the smoke run. | Not run. |
| CXF-B2-T1 | CXF-B2-AC1 | CXF-R7-T1 | Reproduce the dropped namespace tool on the baseline. | blocked | Request log and llama.cpp prompt token count. | Blocked on CXF-R7. |
| CXF-B2-T2 | CXF-B2-AC1, AC2, AC3 | CXF-B2-T1 | Capability flag, flattening, and mapping back. | pending | 6 tests, then the smoke and bench runs. | Not run. |
| CXF-B3-T1 | CXF-B3-AC1, AC2 | CXF-R7-T1 | Find telemetry, update-check, and search default sites; change the defaults. | pending | 5 tests, then the `strace` smoke run. | Not run. |

Run `cargo test -p codex-core`, `cargo test -p codex-tools`,
`cargo test -p codex-model-provider-info`, and `cargo test -p codex-config`
before the first change and after the last (working rules "Testing").

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CXF-B1-AC1 to CXF-B3-AC2 | unverified | Not run | Not recorded | See each criterion. | No evidence yet. | Run after the tasks. |

## Rollout and recovery

No durable data changes. Each fix is off unless its flag is set (B1, B2),
so recovery is to unset the flag. B3 changes defaults for every user of the
fork; recovery is explicit opt-in in `config.toml` using the types in B3's
behavior table. Public naming clearance remains a publication gate (D7).

## Open decisions

- D3 selects explicit provider flags; do not infer capabilities from the
  endpoint hostname.
- The user approved the revised token acceptance in CXF-B2-AC3 and built-in
  search off by default in CXF-B3. A future token budget and any Exa or
  Firecrawl deployment need separate work; neither blocks this milestone.

No product decisions remain open in this child. Reproduction of B1/B2,
the default source sites, and all runtime acceptance remain unverified.

---

## Change control

Follow `docs/spec-template.md` "Change control".
