"""ResponseFlowEngine tests.

23 tests total:
  7 unit      — ResponseFlowEngine with mock panel (no Pilot)
  10 widget   — require app.run_test() (mount, call_after_refresh)
  6 integration — full Pilot, write_output() → DOM visible

Run with:
    pytest -o "addopts=" tests/tui/test_response_flow.py -v
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text

from hermes_cli.tui.app import HermesApp
from tests.tui._non_archive import make_non_archive_app
from tests.tui.test_browse_minimap_lifecycle import archive_app_factory
from tests.tui.test_transcript_rollout import ready
from tests.tui._archive_stream import kind, source, stream, turn_entries, turn_prose
from tests.tui.test_transcript_panel_integration import produce, settle
from types import SimpleNamespace
from textual.widgets import Button

from hermes_cli.tui.constants import GLYPH_COLLAPSE, GLYPH_EXPAND
from hermes_cli.tui.transcript.replay import HistoricalSegment
from hermes_cli.tui.widgets import (
    CopyableRichLog,
    OutputPanel,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------



def make_engine():
    """Create a ResponseFlowEngine with mocked DOM dependencies.

    Returns (engine, prose_log, panel_mock).
    The prose_log is a real CopyableRichLog — needed for _plain_lines inspection.
    panel.mount is a MagicMock — code block mounts won't actually happen,
    but _open_code_block() won't crash.
    """
    from hermes_cli.tui.response_flow import ResponseFlowEngine

    log = CopyableRichLog(markup=False)
    # flow_panel: lightweight stub for ResponseFlowEngine (not an OutputPanel spec mock)
    flow_panel = MagicMock()
    flow_panel._msg_id = 1
    flow_panel._prose_blocks = []
    flow_panel.response_log = log
    flow_panel.app.get_css_variables.return_value = {
        "preview-syntax-theme": "monokai",
        "app-bg": "#1e1e1e",
    }
    engine = ResponseFlowEngine(panel=flow_panel)
    engine._prose_log = log  # wire the real log
    return engine, log, flow_panel


async def _settle(pilot, delay: float = 0.3) -> None:
    """Wait for stream ingress to deliver queued output to the widgets.

    Delivery runs through the shared frame scheduler, so a 0.05 s sleep fails
    when the machine is busy.
    """
    await asyncio.sleep(delay)
    await pilot.pause()
    app = pilot.app
    await settle(SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                                 window=app._output_panel.history_window))


# ---------------------------------------------------------------------------
# Unit tests — no Pilot
# ---------------------------------------------------------------------------

def test_prose_passthrough():
    """Plain line passes through and lands in _plain_lines.

    StreamingBlockBuffer buffers every plain line for setext lookahead — emits
    on next line or flush().  Call engine.flush() to simulate turn end.
    """
    engine, log, _ = make_engine()
    engine.process_line("hello world")
    engine.flush()  # drain StreamingBlockBuffer setext lookahead
    assert log._plain_lines, "no plain lines written"
    assert "hello world" in log._plain_lines[0]


def test_bold_inline():
    """**bold** markers consumed — plain text stored without ** markers."""
    engine, log, _ = make_engine()
    engine.process_line("**bold** text")
    engine.flush()
    assert log._plain_lines, "no plain lines written"
    assert "**" not in log._plain_lines[0]
    assert "bold" in log._plain_lines[0]


def test_h1_heading():
    """# heading marker consumed — plain text has no # prefix."""
    engine, log, _ = make_engine()
    engine.process_line("# Section Header")
    engine.flush()
    assert log._plain_lines, "no plain lines written"
    assert "#" not in log._plain_lines[0]
    assert "Section Header" in log._plain_lines[0]


def test_bullet_list():
    """Bullet item gets written — plain text has content."""
    engine, log, _ = make_engine()
    engine.process_line("- item one")
    engine.flush()
    assert log._plain_lines, "no plain lines written"
    assert "item one" in log._plain_lines[0]


def test_blockquote():
    """> blockquote gets written — plain text has content."""
    engine, log, _ = make_engine()
    engine.process_line("> quoted text")
    engine.flush()
    assert log._plain_lines, "no plain lines written"
    assert "quoted text" in log._plain_lines[0]


def test_setext_heading_lookahead():
    """Setext heading resolved by StreamingBlockBuffer — one plain line emitted."""
    engine, log, _ = make_engine()
    engine.process_line("Section")
    assert len(log._plain_lines) == 0, "expected lookahead buffering"
    engine.process_line("=======")
    assert len(log._plain_lines) == 1
    assert "Section" in log._plain_lines[0]


def test_make_rule_uses_log_width():
    """Horizontal rules use the log width resolution path, not terminal Rule width."""
    from hermes_cli.tui.response_flow import _make_rule

    class _Stub:
        def __init__(self) -> None:
            self.scrollable_content_region = MagicMock(width=37)
            self.size = MagicMock(width=80)
            self.app = MagicMock()
            self.app.size.width = 120

    rule = _make_rule(_Stub())
    assert isinstance(rule, Text)
    assert rule.plain == "─" * 37



# ---------------------------------------------------------------------------
# Archive tests — write_output() → archive entries and their controls
# ---------------------------------------------------------------------------

async def _press(ctx, entry, selector: str):
    entry_id = entry.descriptor["entry_id"]
    button = entry.query_one(selector, Button)
    button.focus()
    button.press()
    await settle(ctx)
    return ctx.window.views[entry_id]


@pytest.mark.asyncio
async def test_horizontal_rule_emits_rich_rule(archive_app_factory):
    """A '---' line stays visible in the turn once the turn ends.

    StreamingBlockBuffer buffers '---' as a potential setext-H2 underline.
    The pending line is flushed when the turn ends.
    """
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["---\n"])
        assert "---" in turn_prose(ctx)


@pytest.mark.asyncio
async def test_code_block_opens_streaming_block(archive_app_factory):
    """Opening a code fence creates one code entry that names its language."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\n", "x = 1\n"], end=False)
        blocks = turn_entries(ctx, "code")
        assert len(blocks) == 1
        assert blocks[0].segments[0]["continuation"]["language"] == "python"


@pytest.mark.asyncio
async def test_code_block_streams_lines(archive_app_factory):
    """Lines inside a code fence go to the code entry in order."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\n", "x = 1\n", "y = 2\n", "z = 3\n"], end=False)
        block = turn_entries(ctx, "code")[0]
        assert source(block) == "x = 1\ny = 2\nz = 3\n"


@pytest.mark.asyncio
async def test_code_block_complete_on_close(archive_app_factory):
    """Closing fence seals the code entry and keeps the whole source."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\n", "line1\n", "line2\n", "```\n"], end=False)
        block = turn_entries(ctx, "code")[0]
        assert block.descriptor["sealed"]
        assert source(block) == "line1\nline2\n"


@pytest.mark.asyncio
async def test_code_block_flush_incomplete(archive_app_factory):
    """Ending the turn mid-fence seals the code entry with the lines received."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\n", "x = 1\n", "y = 2\n"])
        block = turn_entries(ctx, "code")[0]
        assert block.descriptor["sealed"]
        assert source(block) == "x = 1\ny = 2\n"


@pytest.mark.asyncio
async def test_multiple_code_blocks_in_one_turn(archive_app_factory):
    """Two code fences produce two code entries, both sealed."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\nfoo\n```\n", "between\n", "```bash\necho hi\n```\n"])
        blocks = turn_entries(ctx, "code")
        assert [source(block) for block in blocks] == ["foo\n", "echo hi\n"]
        assert all(block.descriptor["sealed"] for block in blocks)


@pytest.mark.asyncio
async def test_code_fence_after_pending_prose(archive_app_factory):
    """Setext lookahead line is flushed to prose before code block opens."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        # "potential heading" followed immediately by fence — StreamingBlockBuffer must flush
        ctx = await stream(app, pilot, ["potential heading\n", "```python\n", "x = 1\n", "```\n"], end=False)
        assert [kind(entry) for entry in turn_entries(ctx)] == ["prose", "code"]
        assert "potential heading" in turn_prose(ctx)


@pytest.mark.asyncio
async def test_prose_after_code_block_in_new_section(archive_app_factory):
    """Post-code prose renders below the code block in timeline order."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\n", "x = 1\n", "```\n", "post-code prose\n"])
        entries = turn_entries(ctx)
        assert [kind(entry) for entry in entries] == ["code", "prose"]
        assert "post-code prose" in source(entries[-1])


@pytest.mark.asyncio
async def test_multiple_fences_correct_prose_sections(archive_app_factory):
    """prose1 → fence1 → prose2 → fence2 → prose3 lands in 3 separate sections."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [
            "prose1\n", "```python\ncode1\n```\n", "prose2\n", "```bash\ncode2\n```\n", "prose3\n",
        ])
        entries = turn_entries(ctx)
        assert [kind(entry) for entry in entries] == ["prose", "code", "prose", "code", "prose"]
        assert [source(entry).strip() for entry in entries if kind(entry) == "prose"] == [
            "prose1", "prose2", "prose3",
        ]


@pytest.mark.asyncio
async def test_all_prose_text_empty_sections(archive_app_factory):
    """Consecutive fences with no prose between them create no prose entry."""

    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        # fence immediately followed by fence — no prose between them
        ctx = await stream(app, pilot, ["```python\nfoo\n```\n", "```bash\nbar\n```\n"], end=False)
        assert [kind(entry) for entry in turn_entries(ctx)] == ["code", "code"]
        assert turn_prose(ctx) == ""


# ---------------------------------------------------------------------------
# Integration tests — full Pilot, write_output() → archive visible
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_streaming_bold_visible_in_log(archive_app_factory):
    """**bold** text has no ** markers in the visible prose."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["**bold** text\n"])
        assert "**" not in turn_prose(ctx)
        assert "bold" in turn_prose(ctx)


@pytest.mark.asyncio
async def test_raw_response_text_preserves_unprocessed_tail(archive_app_factory):
    """Turn end keeps a tail that has no newline."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["**bold** tail"])
        assert "bold tail" in turn_prose(ctx)


@pytest.mark.asyncio
async def test_code_block_streams_live(archive_app_factory):
    """Lines inside a code fence appear before the fence closes."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\n", "print('hello')\n"], end=False)
        block = turn_entries(ctx, "code")[0]
        assert not block.descriptor["sealed"]
        assert source(block) == "print('hello')\n"


@pytest.mark.asyncio
async def test_code_block_finalizes_on_close(archive_app_factory):
    """Complete code block is sealed; its source holds raw code without escapes."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\n", "x = 1\n", "```\n"])
        block = turn_entries(ctx, "code")[0]
        assert block.descriptor["sealed"]
        assert source(block) == "x = 1\n"
        assert "\x1b" not in source(block)


@pytest.mark.asyncio
async def test_code_block_flush_on_agent_stop(archive_app_factory):
    """Agent stops mid-fence → the code entry is sealed and content preserved."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\n", "x = 1\n"])
        block = turn_entries(ctx, "code")[0]
        assert block.descriptor["sealed"]
        assert source(block) == "x = 1\n"


@pytest.mark.asyncio
async def test_copy_prose_plain_text(archive_app_factory):
    """Visible prose has no ** markers and no ANSI codes."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["**bold** text\n"])
        assert "**" not in turn_prose(ctx)
        assert "\x1b" not in turn_prose(ctx)


@pytest.mark.asyncio
async def test_complete_code_block_has_syntax(archive_app_factory):
    """Completed single-line code is sealed, highlighted by language, and cannot collapse."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\nfoo\n```\n"])
        block = turn_entries(ctx, "code")[0]
        assert block.descriptor["sealed"]
        assert block.segments[0]["continuation"]["language"] == "python"
        assert not block.query(".history-code-toggle")


@pytest.mark.asyncio
async def test_footer_absent_during_streaming(archive_app_factory):
    """No collapse control is offered while the code is still streaming."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\n", "x = 1\n", "y = 2\n"], end=False)
        block = turn_entries(ctx, "code")[0]
        assert not block.descriptor["sealed"], "block must still be streaming"
        assert not block.query(".history-code-toggle")


@pytest.mark.asyncio
async def test_footer_toggle_collapses_code_log(archive_app_factory):
    """Code collapse must hide the body and allow the user to restore it."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\nfoo\nbar\n```\n"])
        block = turn_entries(ctx, "code")[0]
        assert str(block.query_one(".history-code-toggle", Button).label) == GLYPH_COLLAPSE
        assert not block.collapsed

        block = await _press(ctx, block, ".history-code-toggle")
        assert block.collapsed
        assert str(block.query_one(".history-code-toggle", Button).label) == GLYPH_EXPAND
        assert not block.query(HistoricalSegment)

        block = await _press(ctx, block, ".history-code-toggle")
        assert not block.collapsed
        assert str(block.query_one(".history-code-toggle", Button).label) == GLYPH_COLLAPSE
        assert source(block) == "foo\nbar\n"


@pytest.mark.asyncio
async def test_block_toggle_collapsed_updates_footer_and_log(archive_app_factory):
    """The collapse control updates its accessible action name together with the body."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\nfoo\nbar\n```\n"])
        block = turn_entries(ctx, "code")[0]
        assert "collapse" in block.query_one(".history-code-toggle", Button).tooltip.lower()

        block = await _press(ctx, block, ".history-code-toggle")
        assert "expand" in block.query_one(".history-code-toggle", Button).tooltip.lower()
        assert not block.query(HistoricalSegment)

        block = await _press(ctx, block, ".history-code-toggle")
        assert "collapse" in block.query_one(".history-code-toggle", Button).tooltip.lower()
        assert block.query(HistoricalSegment)


@pytest.mark.asyncio
async def test_single_line_code_block_no_controls(archive_app_factory):
    """Single-line code cannot collapse; it keeps only its copy control."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["```python\nfoo\n```\n"])
        block = turn_entries(ctx, "code")[0]
        assert not block.query(".history-code-toggle")
        assert len(block.query(".history-copy")) == 1


@pytest.mark.asyncio
async def test_code_block_followed_by_prose(archive_app_factory):
    """Code block and trailing prose both render correctly."""
    app = archive_app_factory()
    async with app.run_test(size=(100, 40)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [
            "```java\npublic class HelloWorld {\n  public static void main(String[] args) {\n    System.out.println(\"Hello\");\n  }\n}\n```\n",
            "Explanation:\nfoo\nbar\n",
        ])
        entries = turn_entries(ctx)
        assert kind(entries[0]) == "code"
        assert entries[0].descriptor["sealed"]
        assert {kind(entry) for entry in entries[1:]} == {"prose"}
        assert turn_prose(ctx) == "Explanation:\nfoo\nbar"


@pytest.mark.asyncio
async def test_indented_code_block_mounts_widget(archive_app_factory):
    """Markdown-style indented code blocks should render as code entries."""
    app = archive_app_factory()
    async with app.run_test(size=(100, 40)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [
            "Here's a classic Java Hello World:\n",
            "\n",
            "    public class HelloWorld {\n",
            "        public static void main(String[] args) {\n",
            "            System.out.println(\"Hello, World!\");\n",
            "        }\n",
            "    }\n",
            "\n",
            "Run it:\n",
        ])
        entries = turn_entries(ctx)
        block = turn_entries(ctx, "code")[0]
        assert block.descriptor["sealed"]
        assert "public class HelloWorld" in source(block)
        assert len([entry for entry in entries if kind(entry) == "prose"]) >= 2
        assert source(entries[-1]) == "Run it:"


@pytest.mark.asyncio
async def test_source_like_prose_routes_to_prose_not_code(archive_app_factory):
    """Unfenced source-looking lines must go to prose, NOT a synthetic code block.

    IN_SOURCE_LIKE heuristic removed (PFR-1): any unfenced content that looks
    like source code is rendered as prose — preserving word-wrap and emoji
    shortcode expansion.
    """
    app = archive_app_factory()
    async with app.run_test(size=(100, 40)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [
            "Sure, here's a classic Java Hello World:\n",
            "public class HelloWorld {\n",
            "    public static void main(String[] args) {\n",
            "        System.out.println(\"Hello, World!\");\n",
            "    }\n",
            "}\n",
            "\n",
            "To run it:\n",
            "javac HelloWorld.java\n",
            "java HelloWorld\n",
            "\n",
            "Output:\n",
            "Hello, World!\n",
        ])
        blocks = turn_entries(ctx, "code")
        # The "Output:\n" + "Hello, World!\n" pair triggers the intro-label
        # code-block promotion (separate from IN_SOURCE_LIKE). Java source and
        # "javac" command lines go to prose because IN_SOURCE_LIKE is removed.
        assert len(blocks) <= 1, (
            f"At most 1 block expected (intro-label only, not IN_SOURCE_LIKE); got {len(blocks)}"
        )
        if blocks:
            assert "Hello, World!" in source(blocks[0])
        prose = turn_prose(ctx)
        assert "To run it:" in prose
        assert "public class HelloWorld" in prose


@pytest.mark.asyncio
async def test_unfenced_source_and_bullets_all_route_to_prose(archive_app_factory):
    """All unfenced content — source-like lines and bullets — must land in prose.

    IN_SOURCE_LIKE heuristic removed (PFR-1): there are zero synthetic code blocks.
    """
    app = archive_app_factory()
    async with app.run_test(size=(100, 50)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [
            "Sure, here's a simple Java Hello World example:\n",
            "public class HelloWorld {\n",
            "    public static void main(String[] args) {\n",
            "        System.out.println(\"Hello, World!\");\n",
            "    }\n",
            "}\n",
            "\n",
            "How it works:\n",
            "• public class HelloWorld - defines a public class named HelloWorld\n",
            "• public static void main(String[] args) - the entry point Java looks for\n",
            "• System.out.println(\"Hello, World!\"); - prints to the console\n",
            "\n",
            "Want to see something more interesting next?\n",
        ])
        assert not turn_entries(ctx, "code"), "IN_SOURCE_LIKE removed — no synthetic code blocks"
        prose = turn_prose(ctx)
        assert "How it works:" in prose
        assert "defines a public class named HelloWorld" in prose
        assert "the entry point Java looks for" in prose
        assert "Want to see something more interesting next?" in prose


@pytest.mark.asyncio
async def test_source_like_lines_followed_by_prose_all_route_to_prose(archive_app_factory):
    """Source-looking lines followed by plain prose all land in prose — no crash, no code block.

    IN_SOURCE_LIKE removed (PFR-1): the old heuristic that opened a synthetic
    code block on consecutive 'source-ish' lines is gone.
    """
    app = archive_app_factory()
    async with app.run_test(size=(100, 40)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [
            "javac HelloWorld.java\n",
            "java HelloWorld\n",
            "Let me run the relevant TUI tests to verify nothing is broken.\n",
        ])
        assert not turn_entries(ctx, "code"), "IN_SOURCE_LIKE removed — no synthetic code blocks"
        prose = turn_prose(ctx)
        assert "javac HelloWorld.java" in prose
        assert "Let me run the relevant TUI tests to verify nothing is broken." in prose


@pytest.mark.asyncio
async def test_output_label_promotes_single_plain_line_to_code_block(archive_app_factory):
    """`Output:` followed by a single plain line should still get a code block."""
    app = archive_app_factory()
    async with app.run_test(size=(100, 40)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["Output:\n", "Hello, World!\n", "\n", "Next line of prose.\n"])
        assert source(turn_entries(ctx, "code")[0]).rstrip("\n") == "Hello, World!"
        assert "Next line of prose." in turn_prose(ctx)


@pytest.mark.asyncio
async def test_inline_output_label_value_promotes_single_line_code_block(archive_app_factory):
    """`Output: value` on one line should still render a one-line code block."""
    app = archive_app_factory()
    async with app.run_test(size=(100, 40)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["Output: Hello, World!\n", "Next line of prose.\n"])
        assert source(turn_entries(ctx, "code")[0]).rstrip("\n") == "Hello, World!"
        assert "Output:" in turn_prose(ctx)
        assert "Next line of prose." in turn_prose(ctx)


@pytest.mark.asyncio
async def test_prenumbered_source_lines_route_to_prose(archive_app_factory):
    """Pre-numbered unfenced lines must route to prose (no synthetic code block).

    IN_SOURCE_LIKE removed (PFR-1): lines like '1 │ public class …' are prose.
    """
    app = archive_app_factory()
    async with app.run_test(size=(100, 40)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [
            "1 │ public class HelloWorld {\n",
            "2 │     public static void main(String[] args) {\n",
            "3 │         System.out.println(\"Hello\");\n",
            "4 │     }\n",
            "5 │ }\n",
        ])
        assert not turn_entries(ctx, "code"), "IN_SOURCE_LIKE removed — pre-numbered unfenced lines go to prose"
        assert "public class HelloWorld" in turn_prose(ctx)


@pytest.mark.asyncio
async def test_space_separated_prenumbered_lines_route_to_prose(archive_app_factory):
    """Space-separated pre-numbered unfenced lines route to prose (no synthetic code block).

    IN_SOURCE_LIKE removed (PFR-1): lines like '1  public class …' are prose.
    """
    app = archive_app_factory()
    async with app.run_test(size=(100, 40)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [
            "1  public class HelloWorld {\n",
            "2      public static void main(String[] args) {\n",
            "3          System.out.println(\"Hello\");\n",
            "4      }\n",
            "5  }\n",
        ])
        assert not turn_entries(ctx, "code"), "IN_SOURCE_LIKE removed — pre-numbered unfenced lines go to prose"
        assert "public class HelloWorld" in turn_prose(ctx)


# ---------------------------------------------------------------------------
# K3 findings — still on the legacy display until the user decides
# ---------------------------------------------------------------------------
# The archive display ignores HERMES_MARKDOWN=0 and has no copy-flash class.
# See specs/aod-verification/test-migration.md, "Response-flow K3 findings".

def _legacy_history_cli() -> MagicMock:
    """Mock CLI with output history off.

    The default policy is windowed. Its preflight rejects a MagicMock session
    and drops stream output, which hides the response-flow behavior under test.
    """
    cli = MagicMock()
    cli.config = {"display": {}}
    return cli


async def _legacy_settle(pilot, delay: float = 0.3) -> None:
    """Wait for stream ingress to deliver queued output to the widgets.

    Delivery runs through the shared frame scheduler, so a 0.05 s sleep fails
    when the machine is busy.
    """
    await asyncio.sleep(delay)
    await pilot.pause()


async def _run_turn(app: HermesApp, pilot, *, chunks: list[str] | None = None) -> None:
    """Simulate one agent turn: activate → optional output → deactivate."""
    app.agent_running = True
    await pilot.pause()
    for chunk in (chunks or []):
        app.write_output(chunk)
    await _settle(pilot)
    app.agent_running = False
    await pilot.pause()


async def _run_turn(app: HermesApp, pilot, *, chunks: list[str] | None = None) -> None:
    """Simulate one agent turn: activate → optional output → deactivate."""
    app.agent_running = True
    await pilot.pause()
    for chunk in (chunks or []):
        app.write_output(chunk)
    await _legacy_settle(pilot)
    app.agent_running = False
    await pilot.pause()


def test_markdown_disabled(monkeypatch):
    """MARKDOWN_ENABLED=False → engine not created → raw text written."""
    monkeypatch.setattr("hermes_cli.tui.response_flow.MARKDOWN_ENABLED", False)

    async def _inner():
        app = make_non_archive_app(_legacy_history_cli())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            app.write_output("**bold**\n")
            await _legacy_settle(pilot)
            panel = app.query_one(OutputPanel).current_message
            assert panel is not None
            # engine was not created — raw text stored
            assert panel._response_engine is None
            assert "**bold**" in panel.response_log._plain_lines[0]

    import asyncio as _asyncio
    _asyncio.get_event_loop().run_until_complete(_inner())


@pytest.mark.asyncio
async def test_copy_flashes_border_class():
    """block.flash_copy() adds --copy-flash class."""
    from unittest.mock import patch
    from hermes_cli.tui.widgets import StreamingCodeBlock

    app = make_non_archive_app(_legacy_history_cli())
    async with app.run_test(size=(80, 24)) as pilot:
        await _run_turn(app, pilot, chunks=["```python\nfoo = 42\n```\n"])
        await pilot.pause()

        block = app.query_one(OutputPanel).current_message.query_one(StreamingCodeBlock)
        assert block._state == "COMPLETE"

        with patch.object(app._svc_theme, "copy_text_with_hint") as mock_copy:
            app.ctx.copy_code_block(block)
            await pilot.pause()

        mock_copy.assert_called_once()
        assert "foo = 42" in mock_copy.call_args[0][0]
        assert block.has_class("--copy-flash")


@pytest.mark.asyncio
async def test_code_block_copy_content_strips_ansi_sequences(archive_app_factory):
    """Code-block clipboard content must use plain source text, not terminal escapes."""
    from hermes_cli.tui.widgets import StreamingCodeBlock

    app = archive_app_factory()
    async with app.run_test(size=(100, 40)) as pilot:
        await ready(app)
        ctx = SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                              window=app._output_panel.history_window)
        await produce(ctx, app.echo_user_message, "Synthetic question")
        await settle(ctx)
        await pilot.pause()
        msg = app.query_one(OutputPanel).new_message()
        block = StreamingCodeBlock(lang="python")
        await msg.mount(block)
        await pilot.pause()

        block.append_line("\x1b[97mprint('hello')\x1b[39m")
        block.append_line("\x1b[31mvalue = 42\x1b[0m")
        block.complete(app.get_css_variables())
        await _settle(pilot)

        assert block.copy_content() == "print('hello')\nvalue = 42"


# ---------------------------------------------------------------------------
# _normalize_ansi_for_render — multi-param CSI regression
# ---------------------------------------------------------------------------

def test_normalize_ansi_preserves_multi_param_csi():
    """_normalize_ansi_for_render must not strip ';37m' from '\x1b[1;37m'.

    Regression: the old _ORPHAN_RE used (?<!\x1b) which only checked for the
    ESC byte.  A multi-param sequence like \x1b[1;37m has ';37m' preceded by
    '1' (not \x1b), so the orphan pattern incorrectly stripped it, leaving
    \x1b[1.  Rich's ANSI parser then interpreted \x1b[1M as CSI "scroll up"
    (consuming the 'M'), causing the first character of heading content to
    disappear from the rendered output.
    """
    from hermes_cli.tui.ansi import normalize_ansi_for_render as _normalize_ansi_for_render, strip_ansi as _strip_ansi
    from rich.text import Text
    from agent.rich_output import apply_block_line, apply_inline_markdown

    for heading in [
        "## Markdown Features Showcase",
        "## Footnotes",
        "## Inline Source Citations",
        "## LaTeX Math",
        "# Top Level Heading",
    ]:
        block_ansi = apply_block_line(heading)
        inline_ansi = apply_inline_markdown(block_ansi)
        normalized = _normalize_ansi_for_render(inline_ansi)
        plain = _strip_ansi(inline_ansi)
        rich_plain = Text.from_ansi(normalized).plain
        assert rich_plain == plain, (
            f"First char dropped from heading {heading!r}: "
            f"expected {plain!r}, got {rich_plain!r}"
        )


def test_normalize_ansi_strips_true_orphan_fragments():
    """_normalize_ansi_for_render should still strip truly orphaned CSI fragments."""
    from hermes_cli.tui.ansi import normalize_ansi_for_render as _normalize_ansi_for_render

    # A truly orphaned [0m (no preceding \x1b or digit) should be stripped
    result = _normalize_ansi_for_render("hello[0mworld")
    assert "[0m" not in result
    assert "hello" in result
    assert "world" in result


def test_normalize_ansi_preserves_rgb_color():
    """24-bit color sequences (\x1b[38;2;R;G;Bm) must not be corrupted."""
    from hermes_cli.tui.ansi import normalize_ansi_for_render as _normalize_ansi_for_render, strip_ansi as _strip_ansi
    from rich.text import Text

    # RGB + bold: \x1b[1;38;2;88;166;255m
    ansi = "\x1b[1;38;2;88;166;255mHello World\x1b[0m"
    normalized = _normalize_ansi_for_render(ansi)
    plain = _strip_ansi(ansi)
    rich_plain = Text.from_ansi(normalized).plain
    assert rich_plain == plain, (
        f"RGB color heading dropped char: expected {plain!r}, got {rich_plain!r}"
    )


def test_detect_lang_prefers_java_for_short_hello_world_snippet():
    """Short Java snippets should not fall back to plain text."""
    from hermes_cli.tui.response_flow import _detect_lang

    code = (
        "public class HelloWorld {\n"
        "    public static void main(String[] args) {\n"
        "        System.out.println(\"Hello, World!\");\n"
        "    }\n"
        "}"
    )
    assert _detect_lang(code) == "java"


def test_detect_lang_prefers_bash_for_command_blocks():
    """Command-only blocks should finalize with shell highlighting."""
    from hermes_cli.tui.response_flow import _detect_lang

    code = "javac HelloWorld.java\njava HelloWorld"
    assert _detect_lang(code) == "bash"


def test_detect_lang_identifies_diff():
    """Diff output with +/- markers should be detected as diff, not Python."""
    from hermes_cli.tui.response_flow import _detect_lang

    # Pure added lines (what model outputs for git diff without ```diff fence)
    diff = "+def test_foo():\n+    pass\n+    assert True"
    assert _detect_lang(diff) == "diff"

    # Mixed add/delete/context
    diff2 = " def foo():\n-    old\n+    new\n+    extra\n def bar():"
    assert _detect_lang(diff2) == "diff"

    # Regular Python must NOT be detected as diff
    py = "def test_foo():\n    pass\n    assert True"
    assert _detect_lang(py) == "python"


# ---------------------------------------------------------------------------
# List hanging indent tests
# ---------------------------------------------------------------------------

def test_ol_item_gets_hanging_indent():
    """Ordered list item should be pre-wrapped with hanging indent."""
    engine, log, _ = make_engine()
    long_item = "1. " + "x" * 80  # exceeds _LIST_WRAP_WIDTH (75)
    engine.process_line(long_item)
    engine.flush()
    assert log._plain_lines, "no plain lines written"
    # Second line (continuation) should be indented by 3 ("1. ".length)
    combined = "\n".join(log._plain_lines)
    lines = combined.split("\n")
    assert len(lines) >= 2, f"expected wrapped line, got: {lines}"
    assert lines[1].startswith("   "), f"continuation should be indented 3 spaces, got: {repr(lines[1])}"


def test_ul_item_gets_hanging_indent():
    """Unordered list item should be pre-wrapped with hanging indent."""
    engine, log, _ = make_engine()
    long_item = "- " + "y" * 80  # exceeds _LIST_WRAP_WIDTH (75)
    engine.process_line(long_item)
    engine.flush()
    assert log._plain_lines, "no plain lines written"
    combined = "\n".join(log._plain_lines)
    lines = combined.split("\n")
    assert len(lines) >= 2, f"expected wrapped line, got: {lines}"
    assert lines[1].startswith("  "), f"continuation should be indented 2 spaces, got: {repr(lines[1])}"


def test_prose_after_list_no_indent():
    """Prose following a list should NOT get list continuation indent."""
    engine, log, _ = make_engine()
    engine.process_line("1. First item here")
    engine.process_line("")  # blank line resets indent
    engine.process_line("For tests 1-3, this is prose not a list item.")
    engine.flush()
    combined = "\n".join(log._plain_lines)
    # The prose line should appear without leading spaces
    assert "For tests 1-3" in combined
    for line in combined.split("\n"):
        if "For tests" in line:
            assert not line.startswith("   "), f"prose should not be indented, got: {repr(line)}"


def test_list_indent_resets_on_blank_line():
    """Blank line between list and prose should reset list continuation indent."""
    engine, log, _ = make_engine()
    engine.process_line("- bullet point text")
    engine.process_line("")  # blank → reset
    engine.process_line("Some prose paragraph.")
    engine.flush()
    combined = "\n".join(log._plain_lines)
    for line in combined.split("\n"):
        if "prose paragraph" in line:
            assert not line.startswith("  "), f"prose after blank should not be indented, got: {repr(line)}"


def test_list_prefix_re_no_false_positive():
    """_LIST_PREFIX_RE should not match '1-3' inside prose like 'For tests 1-3'."""
    from hermes_cli.tui.response_flow import _LIST_PREFIX_RE
    assert not _LIST_PREFIX_RE.match("For tests 1-3, something")
    assert not _LIST_PREFIX_RE.match("See items 1-3 for details")
    # Real list items should still match
    assert _LIST_PREFIX_RE.match("1. First item")
    assert _LIST_PREFIX_RE.match("- bullet")
    assert _LIST_PREFIX_RE.match("  - nested bullet")
