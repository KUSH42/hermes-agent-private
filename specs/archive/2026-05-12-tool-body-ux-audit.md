# Tool body UX audit — 2026-05-12

**Source:** three screenshots of a live news-fetching session (`gimme the news`) using `skill` → `mcp__playwright__browser_navigate` → `mcp__playwright__browser_scroll` → `mcp__playwright__browser_snapshot` (×2).

**Branch:** `feat/textual-migration` @ `0835cb5d0`
**Concept freeze:** `docs/concept.md` v3.6 (frozen through 2026-05-11; this audit lands the day after — clauses cited are from v3.6 unchanged).
**Scope:** tool block bodies + warning rendering + nameplate continuity. Not in scope: composer, plan panel, startup banner.

---

## Headline

The session is a *visual stress test* for the MCP browser tools and exposes that **Phase-C body rendering for MCP-wrapped tools degrades to raw single-line JSON**. The bespoke browser renderers exist (`BrowserNavigateRenderer`, `BrowserSnapshotRenderer`) but only one of them matches the MCP-prefixed tool name; the other falls through to `JsonRenderer` which renders the JSON value as a *single Python repr line* with `\n` and `\"` visible. Combined with a flat-text "Tool loop warning", a leaked `stealth_warning` field, and a Rich auto-link styling `/url:` as a hyperlink, the assistant turn looks visibly broken even though the agent's reasoning + final response are correct.

There are 6 distinct issues, ranked HIGH / MED below. None require concept-doc changes; all are renderer + result-filtering work behind the existing 3-axis frame (PHASE × KIND × DENSITY).

---

## H1 — MCP-wrapped browser tools fall through to raw-JSON renderer

**Where seen.** Screenshots 1 + 2:
- `nav` row → body line: `{"success": true, "url": "https://apnews.com/", "title": "...", "stealth_warning": "Running WITHOUT residential p…` (single line, no wrap, truncated mid-word).
- `snap` row → body line: `{"success": true, "snapshot": "  - link \"Enable accessibility\" [ref=e1]:\n   - /url: \"#\"\n  - link \"home page\" [ref=e2]:\n …` (`\"` and `\n` shown as literal escape sequences).

**Root cause.**
`hermes_cli/tui/body_renderers/__init__.py` REGISTRY mounts `BrowserNavigateRenderer` and `BrowserSnapshotRenderer` at Phase-C. Their `can_render()` checks differ:

| Renderer | `can_render()` pattern | MCP-prefixed name `mcp__playwright__browser_navigate` |
|---|---|---|
| `BrowserNavigateRenderer` | exact `tool_name in _NAV_TOOLS` (`browser_navigate.py:46`) | **no match** — falls through to `JsonRenderer` |
| `BrowserSnapshotRenderer` | suffix match `name.endswith(f"__{tok}")` (`browser_snapshot.py:116-118`) | **matches**, but see H2 below |

`BrowserSnapshotRenderer` was hardened by BRF-1 (2026-05-12, see `memory/project_brf1_snapshot_hardening.md`) for exactly this reason. `BrowserNavigateRenderer` was hardened by BTH (2026-05-10) for `render_header=True` only — the suffix-match parity was never added. Result: `nav` shows raw JSON every time MCP is the source.

**Severity:** HIGH. Every browser-driven turn that uses MCP playwright (the default) has at least one `nav` and several `snap` rows; the `nav` row is always the first impression and it is always raw JSON.

**Why concept-clean:** purely a resolver/registry parity bug. No new axis, no new role. Frame (`PHASE × KIND × DENSITY`) is unchanged — this is a `can_render()` predicate fix only.

**Fix path:** **Spec MNAV-1** below. Apply BRF-1's suffix-match pattern to navigate. Add ILBR-2 invariant gate (parity with ILBR-1).

---

## H2 — JSON pretty-print path bypassed for MCP success payloads

**Where seen.** Screenshots 1 + 2. Even when a renderer matches (`snap` via suffix), the *fallback path* (long string fields, error payloads, `nav` after H1 fix) renders escape sequences (`\n`, `\"`) as literal characters because the JSON value is the string-encoded body, not a parsed dict.

**Root cause.**
`fallback.py` has `_maybe_json_pretty()` (TFB-1, 2026-05-12) which calls `json.loads(...)` then `Syntax(..., "json")` with `word_wrap=True`. That path:

1. only fires from `FallbackRenderer.render()` at Phase-C, not from `MCPBodyRenderer` during streaming
2. requires the *body text* to be a single JSON object — when tools yield a JSON string and the streaming tier collected it line-by-line into a `Text.from_ansi` block, `_maybe_json_pretty` is never re-attempted at finalize

The investigation agent confirmed `MCPBodyRenderer.finalize()` (`streaming.py:721-735`) attempts to extract MCP `{"content":[{"type":"text","text":...}]}` envelopes and returns `None` for plain-JSON returns — at which point the streamed Text-from-ANSI block stays visible, escape sequences and all.

**Severity:** HIGH (compounds with H1: 100% of `nav` rows hit this).

**Why concept-clean:** Body renderer behaviour at the Phase-C boundary; concept §3 (PHASE) is unchanged. The chokepoint is `_select_body_renderable` (TFB-1 seam) — it just needs to be reached.

**Fix path:** **Spec JEU-1** below. Re-route Phase-C finalize for MCP renderers through `_select_body_renderable` so JSON-pretty fires regardless of streaming tier. Add ILTBF-2 (parity with ILTBF-1 from TFB-1).

---

## H3 — `stealth_warning` field leaks into user-visible body

**Where seen.** Screenshot 1, `nav` row: `..."stealth_warning": "Running WITHOUT residential p…`.

**Root cause.**
`tools/browser_tool.py:2292` adds `response["stealth_warning"] = "Running WITHOUT residential proxies — …"` when proxies are not configured. The TUI has no filter; the field flows straight to the body renderer and shows on every `nav` (because residential proxies are off by default in dev).

This is operator-facing telemetry — useful in a log, not useful in the tool block where it pushes the actual `url` + `title` off-screen.

**Severity:** MED. Aesthetic + information-density problem, not functional. But it's on every `nav` row, so cumulative cost is high.

**Why concept-clean:** Result-shaping at the tool boundary. `docs/concept.md` §6 (channel rules) is silent on operator-only fields — there is no clause to violate. Recommended: introduce a convention (`_*` prefix or `__hidden__` list) for display-suppressed result keys, applied by the renderer **not** by the tool. Surfacing in a chip/footer is also acceptable (see TLW-1 below for the same problem).

**Fix path:** **Spec SWF-1** below.

---

## H4 — Rich auto-link styles `/url:` as if it were an HTTP link

**Where seen.** Screenshots 1 + 2, `snap` rows: `/url: \"#\"`, `/url: /\n`, etc. The token `/url` is rendered **orange + underlined + bold** as if Rich detected a URL.

**Root cause.**
Two interacting paths:
- `BrowserSnapshotRenderer._render_text_snapshot()` (`browser_snapshot.py:71-98`) builds a `Text` and styles `/url:` matches with `"dim"` style.
- The same renderer (or a wrapping `Text.from_ansi` upstream) leaves the line eligible for Rich's `Highlighter` auto-link regex, which catches `/url` as a path-like and applies a link style on top.

The agent investigation confirmed the regex `_URL_RE = re.compile(r"/url:\s*\"[^\"]*\"")` on `browser_snapshot.py:68`. The applied `dim` style is correct; the *additional* underline/orange comes from Rich's default highlighter.

**Severity:** MED. Visually loud, slightly misleading (it's not actually a clickable URL), but not functionally broken.

**Why concept-clean:** Style application at the renderer boundary. Concept §7 (redundant-signal table) doesn't list `/url:` so this is a stray style only.

**Fix path:** **Spec URLR-1** below. Either (a) set `highlight=False` on the rich Console when rendering snapshot bodies, or (b) pre-escape `/url:` matches to a `Text` span with `no_wrap=True, style="dim cite"` and *strip* highlighter from the span. (b) is preferred because (a) suppresses other helpful highlighting (numbers, etc.).

---

## H5 — Tool-loop warning rendered as flat dim text inline at end of tool body

**Where seen.** Screenshot 2, below the second `snap` body:
```
[Tool loop warning: idempotent_no_progress_warning; count=2; browser_snapshot returned the same result 2 times. Use the result already provided or change the query instead of repeating
```
…followed by a dim-grey horizontal sea of dashes. The warning wraps off the right edge mid-sentence (the closing `repeating]` is clipped).

**Root cause.**
`agent/tool_guardrails.py:398` constructs the label `"Tool loop warning"` and the orchestrator injects it as a *tool result message* on the next turn. The TUI has no handler that routes guardrail decisions to a structured banner; the message flows through the normal tool-result path and the renderer treats it as a continuation of the previous `snap` body (low-density mode + no wrap).

This is exactly the failure mode TH-1 (turn-hallucination affordance, 2026-05-12) solved for zero-byte stalls. Same channel rule (concept §6 channel: *warnings → chip/banner, not body*).

**Severity:** HIGH. The warning is critical signal (the model just hallucinated progress; the user needs to see it) but is rendered with the lowest possible visual weight, immediately after the tool body that *caused* it. Easy to miss; harder to act on.

**Why concept-clean:** Existing role catalogue has `TurnWarningBanner` (from TH-1) and `StatusChip` taxonomy. This is "another instance of warning" not "new clause".

**Fix path:** **Spec TLW-1** below.

---

## H6 — Single-line JSON truncation when `_maybe_json_pretty` does not fire

**Where seen.** Screenshot 1, `skill` body: `{"success": true, "name": "news", "description": "...", "tags": ["news", "headlines", "current-events", "b…` — truncated at right edge with `"b` dangling.

**Root cause.**
The `skill` tool returns a small JSON object. It is rendered by the streaming-tier path (not `FallbackRenderer.render`), so TFB-1's `_maybe_json_pretty` is not consulted. The body has `no_wrap=True` because the underlying `CopyableRichLog` was instantiated without `wrap=True` for this code path (TFB-1 set `wrap=True` only for non-ANSI fallback at Phase-C).

**Severity:** MED. Less prominent than H1/H5 because `skill` rows are rare, but the pattern is the same root cause as H1+H2.

**Why concept-clean:** Same fix surface as JEU-1; addressed by it.

**Fix path:** Subsumed by **JEU-1**. Mention explicitly in JEU-1's test list.

---

## L1 — Nameplate appears only on the first assistant turn of a streaming response

**Where seen.** Screenshot 3 (and inferable from 1+2): first response after `gimme the news` has `● Matrix` nameplate; subsequent reasoning chunks (`Alright, the news skill says…`, `I got a good chunk of headlines…`, `Let me get one more snapshot.`) render as plain prose without any nameplate or role marker between them.

**Status:** This may be intentional (single-nameplate-per-turn). Calling out as **LOW** because the concept doc (`concept.md` §4 redundant signals) explicitly says role nameplate is per-turn not per-block. Including here only to confirm we don't want to revisit.

**Recommendation:** No spec. Document as "by design" in the audit and move on.

---

## Issue → spec mapping

| # | Title | Severity | Spec slug | Owns |
|---|---|---|---|---|
| H1 | MCP nav suffix-match | HIGH | **MNAV-1** | `browser_navigate.py` `can_render` + ILBR-2 |
| H2 | JSON pretty bypass | HIGH | **JEU-1** | `streaming.py` MCPBodyRenderer.finalize → `_select_body_renderable` |
| H3 | stealth_warning leak | MED | **SWF-1** | result-key suppression list + renderer filter |
| H4 | `/url:` auto-link | MED | **URLR-1** | snapshot renderer style + highlighter scope |
| H5 | tool-loop warning flat text | HIGH | **TLW-1** | guardrail → TurnWarningBanner routing |
| H6 | JSON truncation no-wrap | MED | subsumed by JEU-1 | — |
| L1 | nameplate only on first chunk | LOW | none — by design | — |

## Implementation ordering

1. **MNAV-1** first (one-line predicate change; unblocks the visible "nav looks broken" complaint, low blast radius).
2. **JEU-1** next (compounds with MNAV-1; same surface; biggest visual win).
3. **TLW-1** in parallel with MNAV-1 (independent surface — guardrail → banner routing).
4. **SWF-1** + **URLR-1** are cosmetic; do last together.

Targeted tests per spec:
- MNAV-1 → `test_br_navigate_renderer.py`, `test_br_nav_title_size.py`, `test_invariants.py` (ILBR-2)
- JEU-1 → `test_br_navigate_renderer.py`, `test_br_snapshot_renderer.py`, `test_renderer_registry_streaming.py`, `test_invariants.py` (ILTBF-2)
- SWF-1 → `test_br_navigate_renderer.py`, new `test_result_key_suppression.py`
- URLR-1 → `test_br_snapshot_renderer.py`
- TLW-1 → `test_tool_call_state_machine.py`, `test_tool_call_lifecycle_regression.py`, `test_invariants.py` (new ILWARN-1)

## Notes on concept-doc impact

None of H1–H6 require new clauses. All fit cleanly into the existing frame:
- §3 PHASE — unchanged
- §4 KIND — unchanged
- §5 DENSITY — unchanged
- §6 channel rules — TLW-1 *applies* the existing "warnings → chip/banner, not body" rule rather than amending it
- §7 redundant signals — URLR-1 reduces over-signal; aligns with existing rule
- §9 invariants — adds ILBR-2 and ILTBF-2 (parity with existing gates; not new vocabulary)

Freeze is unaffected. v3.6 stays.
