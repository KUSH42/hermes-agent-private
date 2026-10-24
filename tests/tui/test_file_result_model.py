"""FRI acceptance: file-tool transport must not replace readable results."""

from __future__ import annotations

import dataclasses
import json
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.body_renderers import pick_renderer
from hermes_cli.tui.body_renderers._grammar import build_path_header
from hermes_cli.tui.body_renderers.search import (
    NO_MATCHES_TEXT,
    SearchRenderer,
    VirtualSearchList,
)
from hermes_cli.tui.constants import GLYPH_ERR
from hermes_cli.tui.content_classifier import _classify_uncached, classify_content
from hermes_cli.tui.file_result_model import (
    interpret_search_files_result,
    read_file_content,
)
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_category import spec_for
from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
from hermes_cli.tui.tool_payload import ResultKind, ToolPayload
from hermes_cli.tui.tool_result_parse import (
    Chip,
    ParseContext,
    ToolComplete,
    ToolStart,
    _humanize_bytes,
    parse,
)

TRAILER = "\n\n[Hint: Results truncated. Use offset=50 to see more results.]"
GUARDRAIL = "\n\n[Tool loop warning: repeat; count=2; choose another query]"
CONTENT = {
    "total_count": 1,
    "matches": [{"path": "a.py", "line": 3, "content": "needle content"}],
}
FILES = {"total_count": 3, "files": ["c.py", "a.py", "b.py"]}
COUNTS = {"total_count": 3, "counts": {"b.py": 2, "a.py": 1}}
EMPTY = {"total_count": 0}
PROBES = [
    json.dumps(FILES),
    json.dumps(COUNTS),
    json.dumps(EMPTY),
    json.dumps(CONTENT) + TRAILER,
]


def _ctx(raw, name="search_files", *, is_error=False, args=None):
    return ParseContext(
        start=ToolStart(
            name=name, args=args if args is not None else {"pattern": "needle"}
        ),
        complete=ToolComplete(name=name, raw_result=raw, is_error=is_error),
        spec=spec_for(name),
    )


def _payload(raw, name="search_files"):
    return ToolPayload(
        tool_name=name,
        category=spec_for(name).category,
        args={"pattern": "needle"},
        input_display=None,
        output_raw=raw,
    )


def _renderer(raw):
    payload = _payload(raw)
    return SearchRenderer(payload, classify_content(payload))


class TestInterpretationOwner:
    @pytest.mark.parametrize("suffix", ["", TRAILER, GUARDRAIL, TRAILER + GUARDRAIL])
    @pytest.mark.parametrize(
        "data,mode,files,counts,row_count",
        [
            (CONTENT, "content", (), (), 1),
            (FILES, "files", ("c.py", "a.py", "b.py"), (), 3),
            (COUNTS, "count", (), (("b.py", 2), ("a.py", 1)), 2),
            (EMPTY, "empty", (), (), 0),
            (
                {"total_count": 2, "counts": {"z.py": 0, "b.py": 2, "a.py": 0}},
                "count",
                (),
                (("b.py", 2),),
                1,
            ),
            ({"total_count": 0, "counts": {"z.py": 0}}, "empty", (), (), 0),
            (
                {"total_count": 0, "matches": [], "files": [], "counts": {}},
                "empty",
                (),
                (),
                0,
            ),
        ],
    )
    def test_search_files_model_recognizes_each_result_form(
        self, data, mode, files, counts, row_count, suffix
    ):
        """All consumers need the same mode and producer order, even with suffixes."""
        raw = json.dumps(data)
        model = interpret_search_files_result(raw + suffix)
        assert model is not None
        assert (model.mode, model.total_count, model.row_count) == (
            mode,
            data["total_count"],
            row_count,
        )
        assert (model.files, model.counts) == (files, counts)
        assert model.envelope_text == raw
        assert model.next_offset == (50 if TRAILER in suffix else None)
        with pytest.raises(dataclasses.FrozenInstanceError):
            model.mode = "empty"

    @pytest.mark.parametrize(
        "suffix,literal", [(TRAILER, False), (TRAILER + GUARDRAIL, False), ("", True)]
    )
    def test_search_files_model_removes_trailer_and_keeps_next_offset(
        self, suffix, literal
    ):
        """A producer trailer is metadata; identical match text remains content."""
        data = (
            CONTENT
            if not literal
            else {
                "total_count": 1,
                "matches": [{"path": "a.py", "line": 1, "content": TRAILER.strip()}],
            }
        )
        raw = json.dumps(data)
        model = interpret_search_files_result(raw + suffix)
        assert model.envelope_text == raw
        assert model.next_offset == (None if literal else 50)
        assert ("[Hint:" in model.envelope_text) == literal
        assert "[Tool loop" not in model.envelope_text

    @pytest.mark.parametrize(
        "data",
        [
            {"total_count": 0, "error": None},
            {"total_count": True},
            {"total_count": "0"},
            {"total_count": -1},
            {"total_count": 3},
            {"total_count": 1, "files": ["a.py"], "matches": [{}]},
            {"total_count": 0, "matches": {}},
            {"total_count": 1, "files": [2]},
            {"total_count": 0, "files": None},
            {"total_count": 0, "counts": []},
            {"total_count": 1, "counts": {"a.py": True}},
            {"total_count": 1, "counts": {"a.py": "1"}},
            [],
            None,
            {},
            "not JSON",
        ],
    )
    def test_search_files_model_rejects_unrecognized_envelopes(self, data):
        """Unknown or erroneous shapes must retain the existing display path."""
        raw = data if isinstance(data, str) else json.dumps(data)
        assert interpret_search_files_result(raw) is None

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ('{"content":"alpha"}', "alpha"),
            ('{"content":""}', ""),
            ("{}", None),
            ('{"content":3}', None),
            ("[]", None),
            ("broken", None),
        ],
    )
    def test_read_file_content_returns_only_string_content(self, raw, expected):
        """Missing file text must not become fabricated content."""
        assert read_file_content(raw) == expected


class TestReadSummary:
    @pytest.mark.parametrize(
        "content", ["1: alpha\n2: beta", "", "1: café 🐍", "\ud800", TRAILER.strip()]
    )
    def test_read_summary_measures_returned_content(self, content):
        """Read size must describe returned text, including UTF-8 and empty content."""
        raw = json.dumps({"content": content, "file_size": 9999, "total_lines": 2})
        # TB3-17 removes hints before FRI-2 measures decoded content.
        from hermes_cli.tui.file_result_model import strip_truncation_hint

        cleaned, _ = strip_truncation_hint(raw)
        expected = _humanize_bytes(
            len(json.loads(cleaned)["content"].encode("utf-8", errors="replace"))
        )
        summary = parse(_ctx(raw, "read_file", args={"path": "a.py"}))
        assert summary.primary == f"✓ {expected}"
        assert summary.chips == (Chip(expected, "bytes", "neutral"),)
        assert expected != _humanize_bytes(len(raw.encode()))
        assert (
            parse(_ctx(raw, "view")).primary
            == f"✓ {_humanize_bytes(len(cleaned.encode()))}"
        )

    @pytest.mark.parametrize(
        "raw,is_error",
        [
            ('{"status":"unchanged"}', False),
            ("plain file text", False),
            ('{"content":"alpha"}' + GUARDRAIL, False),
            ('{"content":3}', False),
            ('{"content":"","is_binary":true,"error":"binary data"}', True),
        ],
    )
    def test_read_summary_without_string_content_keeps_current_summary(
        self, raw, is_error
    ):
        """Unknown envelopes and errors must keep their existing summary."""
        summary = parse(_ctx(raw, "read_file", is_error=is_error))
        if is_error:
            assert summary.primary == f"{GLYPH_ERR} error"
            assert summary.chips == ()
            assert summary.is_error
        else:
            expected = _humanize_bytes(len(raw.encode()))
            assert summary.primary == f"✓ {expected}"
            assert summary.chips == (Chip(expected, "bytes", "neutral"),)


class TestSearchFilesSummary:
    def test_files_mode_summary_reports_files_and_file_actions(self):
        """A files search must offer the files it found, in producer order."""
        summary = parse(_ctx(json.dumps(FILES)))
        assert summary.primary == "✓ 3 files"
        assert summary.chips == (Chip("3 files", "count", "neutral"),)
        assert [(a.label, a.path_or_url, a.kind) for a in summary.artifacts] == [
            (p, p, "file") for p in FILES["files"]
        ]
        assert [(a.kind, a.payload) for a in summary.actions] == [
            ("open_first", None),
            ("copy_paths", "c.py\na.py\nb.py"),
            ("edit_cmd", "needle"),
        ]
        large = {"total_count": 6, "files": [f"{i}.py" for i in range(6)]}
        summary = parse(_ctx(json.dumps(large), args={}))
        assert len(summary.artifacts) == 6 and summary.artifacts_truncated
        assert [a.kind for a in summary.actions] == ["open_first", "copy_paths"]
        assert parse(_ctx('{"total_count":1,"files":["a.py"]}')).primary == "✓ 1 files"

    def test_count_mode_summary_reports_total_matches(self):
        """A count search must report matches and the number of matching files."""
        summary = parse(_ctx(json.dumps(COUNTS)))
        assert summary.primary == "✓ 3 matches · 2 files"
        assert summary.chips == (Chip("3 matches", "count", "neutral"),)
        assert [(a.path_or_url, a.kind) for a in summary.artifacts] == [
            ("b.py", "file"),
            ("a.py", "file"),
        ]
        assert [(a.kind, a.payload) for a in summary.actions] == [
            ("open_first", None),
            ("copy_paths", "b.py\na.py"),
            ("edit_cmd", "needle"),
        ]

    def test_truncated_files_mode_keeps_next_page_available(self):
        """Truncation must stay visible outside content mode."""
        summary = parse(_ctx(json.dumps(FILES) + TRAILER + GUARDRAIL))
        assert summary.primary == "✓ 3 files"
        assert summary.chips[-1] == Chip("truncated", "status", "warning")
        assert [(a.kind, a.payload) for a in summary.actions] == [
            ("open_first", None),
            ("copy_paths", "c.py\na.py\nb.py"),
            ("edit_cmd", "needle"),
            ("retry", "50"),
        ]
        assert summary.actions[-1].label == "load +50"

    @pytest.mark.parametrize(
        "data,suffix",
        [
            (CONTENT, ""),
            (CONTENT, GUARDRAIL),
            (EMPTY, ""),
            (EMPTY, GUARDRAIL),
            (CONTENT, TRAILER),
            (CONTENT, TRAILER + GUARDRAIL),
            (
                {
                    "total_count": 1,
                    "matches": [
                        {"path": "a.py", "line": 1, "content": TRAILER.strip()}
                    ],
                },
                "",
            ),
            ({"error": "synthetic failure"}, ""),
        ],
    )
    def test_other_search_files_forms_keep_current_summary(self, data, suffix):
        """Recognized content keeps existing counts, actions, and genuine trailers."""
        raw = json.dumps(data)
        summary = parse(_ctx(raw + suffix, is_error="error" in data))
        # Bypass only the new interpreter to obtain the existing parser path.
        with patch(
            "hermes_cli.tui.tool_result_parse.interpret_search_files_result",
            return_value=None,
        ):
            expected = parse(
                _ctx(
                    raw + (TRAILER if TRAILER in suffix else ""),
                    is_error="error" in data,
                )
            )
        if "[Hint:" in raw:
            expected = dataclasses.replace(
                expected,
                chips=tuple(c for c in expected.chips if c.text != "truncated"),
                actions=tuple(a for a in expected.actions if a.kind != "retry"),
            )
        assert summary == expected
        if TRAILER in suffix:
            assert summary.chips[-1] == Chip("truncated", "status", "warning")
            assert (summary.actions[-1].label, summary.actions[-1].payload) == (
                "load +50",
                "50",
            )


class TestSearchFilesBody:
    @pytest.mark.parametrize(
        "raw,mode",
        list(zip(PROBES, ["files", "count", "empty", "content"]))
        + [(json.dumps(CONTENT), "content")],
    )
    def test_search_files_envelopes_classify_as_search(self, raw, mode):
        """Recognition before reading requires the search renderer for every file-search form."""
        payload = _payload(raw)
        result = classify_content(payload)
        assert (result.kind, result.confidence, result.metadata["mode"]) == (
            ResultKind.SEARCH,
            1.0,
            mode,
        )
        assert result.metadata["query"] == "needle"
        assert (
            pick_renderer(
                result, payload, phase=ToolCallState.DONE, density=DensityTier.DEFAULT
            )
            is SearchRenderer
        )

    @pytest.mark.parametrize("raw", ['{"error":"synthetic failure"}', "plain text"])
    def test_unrecognized_search_files_output_keeps_existing_classification(self, raw):
        """Errors must not look like empty searches."""
        assert classify_content(_payload(raw)) == _classify_uncached(
            raw, "search_files", "needle"
        )

    @pytest.mark.parametrize(
        "data,metadata,summary",
        [
            (FILES, ["", "", ""], "3 file(s)"),
            (COUNTS, ["2 matches", "1 matches"], "3 hit(s)"),
        ],
    )
    def test_files_and_count_bodies_show_rows_not_json(self, data, metadata, summary):
        """Users must read paths and counts rather than transport JSON."""
        renderer = _renderer(json.dumps(data))
        paths = data.get("files", list(data.get("counts", {})))
        expected = [
            "  "
            + build_path_header(path, right_meta=meta, colors=renderer.colors).plain
            for path, meta in zip(paths, metadata)
        ]
        assert renderer.build().plain.splitlines() == expected
        assert renderer._build_lines_list() == [
            (text, "hit", path, None) for text, path in zip(expected, paths)
        ]
        assert "{" not in renderer.build().plain
        for density in (DensityTier.DEFAULT, DensityTier.COMPACT):
            assert renderer.summary_line(density=density) == summary

    def test_empty_search_body_says_no_matches(self):
        """An empty result must state its meaning and provide a non-JSON copy payload."""
        renderer = _renderer(json.dumps(EMPTY))
        body = renderer.build()
        assert body.plain == NO_MATCHES_TEXT
        from rich.console import Console

        assert (
            body.get_style_at_offset(Console(), 0).color.name == renderer.colors.muted
        )
        for density in (DensityTier.DEFAULT, DensityTier.COMPACT):
            assert renderer.summary_line(density=density) == NO_MATCHES_TEXT

    @pytest.mark.parametrize("literal", [False, True])
    def test_truncated_content_body_shows_hits_without_trailer(self, literal):
        """Producer trailers disappear while identical text inside matches survives."""
        content = TRAILER.strip() if literal else "needle content"
        data = {
            "total_count": 1,
            "matches": [{"path": "a.py", "line": 3, "content": content}],
        }
        renderer = _renderer(json.dumps(data) + TRAILER + GUARDRAIL)
        assert content in renderer.build().plain
        assert ("[Hint:" in renderer.build().plain) == literal
        assert renderer.copy_text() == content
        assert renderer.summary_line(density=DensityTier.DEFAULT) == "1 hit(s)"
        assert (
            renderer.summary_line(density=DensityTier.COMPACT) == f"{content} · 1 hits"
        )
        data = {
            "total_count": 101,
            "matches": [
                dict(path="a.py", line=i + 1, content="needle content")
                for i in range(101)
            ],
        }
        large = _renderer(json.dumps(data) + TRAILER)
        assert not any("[Hint:" in row[0] for row in large._build_lines_list())

    @pytest.mark.parametrize("mode", ["files", "count"])
    def test_large_files_result_uses_virtual_rows(self, mode):
        """Large searches must keep bounded widgets and openable file paths."""
        paths = [f"synthetic/{i}.py" for i in range(101)]
        data = {
            "total_count": 101,
            mode: paths if mode == "files" else dict.fromkeys(paths, 1),
        }
        if mode == "count":
            data["counts"] = data.pop("count")
        renderer = _renderer(json.dumps(data))
        frame = renderer.build_widget()
        assert isinstance(frame._body, VirtualSearchList)
        rows = renderer._build_lines_list()
        assert len(rows) == 101
        assert rows == [
            (row, "hit", path, None)
            for row, path in zip(renderer.build().plain.splitlines(), paths)
        ]

    @pytest.mark.parametrize(
        "raw,expected",
        list(
            zip(
                PROBES,
                [
                    "c.py\na.py\nb.py",
                    "b.py:2\na.py:1",
                    NO_MATCHES_TEXT,
                    "needle content",
                ],
            )
        ),
    )
    def test_search_copy_text_follows_result_form(self, raw, expected):
        """Non-archive copy must match readable search results."""
        assert _renderer(raw).copy_text() == expected

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "raw,expected",
        list(zip(PROBES, ["c.py", "2 matches", NO_MATCHES_TEXT, "needle content"])),
    )
    async def test_completed_search_files_panel_mounts_search_body(self, raw, expected):
        """The real completion path must replace raw streamed envelopes and retain body copy."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.tool_panel import ToolPanel
        from hermes_cli.tui.widgets import CopyableRichLog

        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(120, 40)) as pilot:
            app.agent_running = True
            await pilot.pause()
            args = {"pattern": "needle"}
            app.tools.start_tool_call("tc-1", "search_files", args)
            await pilot.pause()
            app.tools.complete_tool_call(
                "tc-1",
                "search_files",
                args,
                raw,
                is_error=False,
                summary=parse(_ctx(raw)),
                result_lines=raw.splitlines(),
                duration="0.1s",
            )
            for _ in range(5):
                await pilot.pause()
            panels = list(app.query(ToolPanel))
            assert len(panels) == 1
            panel = panels[0]
            renderer = panel._body_pane._renderer
            assert isinstance(renderer, SearchRenderer)
            logs = list(panel._body_pane.query(CopyableRichLog))
            assert len(logs) == 1
            text = "\n".join(line.text for line in logs[0].lines)
            assert expected in text
            assert '{"total_count"' not in text and "[Hint:" not in text
            assert panel._block.copy_content() == renderer.copy_text()
