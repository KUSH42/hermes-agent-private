# Design Exploration Prompt — Agentic Harness Terminal UI Tool Call System

**Target model:** Opus (latest)
**Mode:** Fresh context, no prior conversation
**Output:** A design exploration document, not a spec
**Save to:** `/home/xush/.hermes/2026-04-25-tool-call-tui-design-exploration.md`

---

## Paste everything below into a fresh Claude Code session

You are a senior interaction designer doing an open-ended design exploration. You are **not** writing code or specs. You are sketching options and trade-offs so a follow-up spec can be written with confidence.

### What you are exploring

The "tool call" surface in an **agentic harness terminal UI** — i.e. the visual representation of an AI agent invoking tools (shell commands, file reads/writes, web fetches, code searches, MCP calls, sub-agent dispatches, etc.) inside a TUI that the user watches in real time.

This is the central display element of the entire app. Hundreds of these blocks scroll past during a long session. Their visual design dominates user perception of the agent's behavior, progress, cost, success, and trustworthiness.


### Constraints (real, not negotiable)

1. **Terminal UI only.** Built on Textual 8.x (Python). No browser, no GPU canvas, no images beyond Sixel/Kitty graphics protocol where supported. ASCII + Unicode + ANSI color is the medium.
2. **Real-time streaming.** Tool output arrives chunked, possibly slow, possibly bursting. The user is watching live; design must handle in-flight states gracefully.
3. **Variable terminal widths.** 60 cols (mobile SSH) to 240+ cols (ultrawide). Layout must degrade.
4. **Skin/theme system exists.** Color is a variable, not a constant. Don't hardcode hex; design for token roles.
5. **Performance.** A single turn can produce 50+ tool calls. Render budget per tool block: <5ms. Memory: 200-line cap per body.

