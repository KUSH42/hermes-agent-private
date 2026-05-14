"""Tests for SPEC-VOC: microcopy voice helpers and banner grammar."""
from __future__ import annotations

import ast
import re
import textwrap
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# VOC-2: format_truncation
# ---------------------------------------------------------------------------

from hermes_cli.tui.tool_blocks._shared import format_truncation


def test_format_truncation_zero_dropped():
    assert format_truncation(200, 200) == "200 lines"


def test_format_truncation_with_unit():
    assert format_truncation(5, 10, "items") == "5/10 items (5 truncated)"


def test_format_truncation_dropped():
    assert format_truncation(200, 300) == "200/300 lines (100 truncated)"


def test_streaming_uses_format_truncation():
    """AST check: no bare '⚠' in cap_msg strings in _streaming.py."""
    src = (
        Path(__file__).parent.parent.parent
        / "hermes_cli/tui/tool_blocks/_streaming.py"
    ).read_text()
    tree = ast.parse(src)
    violations = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value
            if "cap_msg" in src.splitlines()[node.lineno - 1] and "⚠" in val:
                violations.append(f"line {node.lineno}: {val!r}")
    assert not violations, f"⚠ literal found in cap_msg strings: {violations}"


def test_fallback_json_truncation_marks_structural():
    """Truncated JSON fallback uses 'truncated' keyword in appended text."""
    from hermes_cli.tui.body_renderers.fallback import _maybe_json_pretty

    class _FakeColors:
        syntax_theme = "monokai"

    big_dict = {str(i): i for i in range(400)}
    import json
    raw = json.dumps(big_dict)
    result = _maybe_json_pretty(raw, _FakeColors())
    # Result is a Syntax object; get its code attribute
    code = result.code if hasattr(result, "code") else str(result)
    assert "truncated" in code


# ---------------------------------------------------------------------------
# VOC-3: format_relative_time
# ---------------------------------------------------------------------------

from hermes_cli.tui.tool_blocks._shared import format_relative_time


def test_format_relative_time_floor_just_now():
    assert format_relative_time(4) == "just now"
    assert format_relative_time(0) == "just now"
    assert format_relative_time(-1) == "just now"
    assert format_relative_time(5) == "5s ago"


def test_format_relative_time_with_verb():
    assert format_relative_time(3600, verb="completed") == "completed 1h ago"


def test_format_relative_time_units():
    # seconds
    assert format_relative_time(10) == "10s ago"
    assert format_relative_time(59) == "59s ago"
    # minutes
    assert format_relative_time(60) == "1m ago"
    assert format_relative_time(3599) == "59m ago"
    # hours
    assert format_relative_time(3600) == "1h ago"
    assert format_relative_time(86399) == "23h ago"
    # days
    assert format_relative_time(86400) == "1d ago"
    assert format_relative_time(604799) == "6d ago"
    # weeks
    assert format_relative_time(604800) == "1w ago"
    assert format_relative_time(4838399) == "7w ago"
    # absolute date (≥4838400) — just check it's not "ago"
    result = format_relative_time(4838400)
    assert "ago" not in result
    assert re.match(r"\d{4}-\d{2}-\d{2}", result)


def test_session_list_uses_helper():
    """No inline f-string age formatting in _legacy.py."""
    src = (
        Path(__file__).parent.parent.parent
        / "hermes_cli/tui/overlays/_legacy.py"
    ).read_text()
    # Old pattern: f"{int(diff/60)}m ago"
    assert 'm ago"' not in src, "Old inline age format still present in _legacy.py"
    assert "format_relative_time" in src or "_fmt_rel" in src


def test_tool_footer_uses_helper():
    """_format_age is no longer defined in _footer.py."""
    src = (
        Path(__file__).parent.parent.parent
        / "hermes_cli/tui/tool_panel/_footer.py"
    ).read_text()
    assert "def _format_age" not in src, "_format_age still defined in _footer.py"


# ---------------------------------------------------------------------------
# VOC-4: terminal_size_message
# ---------------------------------------------------------------------------

from hermes_cli.tui.services.feedback import terminal_size_message


def test_terminal_size_message_minimum_cols_only():
    msg = terminal_size_message(min_cols=60)
    assert msg == "Terminal too small — resize to ≥60 cols"


def test_terminal_size_message_with_feature():
    msg = terminal_size_message(min_cols=60, feature="/tools")
    assert msg == "Terminal too narrow for /tools — resize to ≥60 cols"


def test_terminal_size_message_cols_and_rows():
    msg = terminal_size_message(min_cols=60, min_rows=20)
    assert "≥60×20" in msg


def test_overlays_use_helper():
    """No old literal strings in tools_overlay.py or min_size_overlay.py."""
    base = Path(__file__).parent.parent.parent / "hermes_cli/tui"
    for fname in ("tools_overlay.py", "min_size_overlay.py"):
        src = (base / fname).read_text()
        assert "terminal_size_message" in src, f"{fname} does not use terminal_size_message"


# ---------------------------------------------------------------------------
# VOC-1: _flash_hint level parameter
# ---------------------------------------------------------------------------

def test_flash_hint_warn_adds_prefix_once():
    """_flash_hint with level=WARN produces '⚠ text', not double-prefixed."""
    from unittest.mock import MagicMock, patch

    app_cls = None
    try:
        from hermes_cli.tui.app import HermesApp
        app_cls = HermesApp
    except Exception:
        pytest.skip("HermesApp not importable in unit test context")

    captured: list[str] = []

    fake_app = MagicMock(spec=app_cls)
    fake_feedback = MagicMock()
    fake_app.feedback = fake_feedback

    from hermes_cli.tui.services.feedback import WARN, ERROR, NORMAL

    # Call the real method via unbound call
    HermesApp._flash_hint(fake_app, "text", level=WARN)
    args, kwargs = fake_feedback.flash.call_args
    text_arg = args[1] if len(args) > 1 else kwargs.get("text", "")
    assert text_arg == "⚠ text", f"Expected '⚠ text', got {text_arg!r}"
    # Ensure no double prefix
    assert text_arg.count("⚠") == 1


def test_flash_hint_info_no_prefix():
    """_flash_hint with level=0 (INFO/default) produces no prefix."""
    try:
        from hermes_cli.tui.app import HermesApp
    except Exception:
        pytest.skip("HermesApp not importable")
    from unittest.mock import MagicMock

    fake_app = MagicMock()
    fake_feedback = MagicMock()
    fake_app.feedback = fake_feedback

    HermesApp._flash_hint(fake_app, "hello")
    args, _ = fake_feedback.flash.call_args
    text_arg = args[1]
    assert "⚠" not in text_arg
    assert text_arg == "hello"


def test_no_warn_prefix_in_message_literal():
    """Migrated files must not embed ⚠ in _flash_hint string literals."""
    base = Path(__file__).parent.parent.parent / "hermes_cli/tui"
    migrated_files = [
        base / "services/commands.py",
        base / "services/context_menu.py",
        base / "services/theme.py",
    ]
    violations: list[str] = []
    pattern = re.compile(r'_flash_hint\([^)]*["\']⚠')
    for fpath in migrated_files:
        src = fpath.read_text()
        for lineno, line in enumerate(src.splitlines(), 1):
            if pattern.search(line):
                violations.append(f"{fpath.name}:{lineno}: {line.strip()}")
    assert not violations, f"⚠ literal still in _flash_hint call:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# VOC-1: voice guide doc
# ---------------------------------------------------------------------------

def test_voice_guide_doc_exists():
    doc = (
        Path(__file__).parent.parent.parent / "docs/microcopy-voice.md"
    )
    assert doc.exists(), "docs/microcopy-voice.md does not exist"
    content = doc.read_text()
    assert "state" in content
    assert "result" in content
    assert "error" in content


# ---------------------------------------------------------------------------
# VOC-5: skill picker empty state
# ---------------------------------------------------------------------------

def test_skill_picker_empty_state_has_hint():
    src = (
        Path(__file__).parent.parent.parent
        / "hermes_cli/tui/overlays/skill_picker.py"
    ).read_text()
    assert "press Escape to clear" in src


def test_skill_undocumented_marked_italic():
    src = (
        Path(__file__).parent.parent.parent
        / "hermes_cli/tui/overlays/skill_picker.py"
    ).read_text()
    assert "(undocumented)" in src
    # Should be wrapped in italic markup
    assert "italic" in src or "[italic]" in src


def test_help_filter_empty_has_hint():
    src = (
        Path(__file__).parent.parent.parent
        / "hermes_cli/tui/overlays/skill_picker.py"
    ).read_text()
    assert "/help skills" in src


# ---------------------------------------------------------------------------
# VOC-6: TurnWarningBanner
# ---------------------------------------------------------------------------

from hermes_cli.tui.widgets.turn_warning_banner import TurnWarningBanner


def test_turn_warning_banner_includes_count():
    """Default banner text includes count."""
    # We can inspect the init by checking the rendered string
    # TurnWarningBanner stores content passed to Static.__init__
    # Patch super().__init__ to capture the string
    from unittest.mock import patch, MagicMock

    captured: list[str] = []

    class _CaptureBanner(TurnWarningBanner):
        def __init__(self, **kwargs):
            # Capture the text that would be passed to Static
            import textual.widgets as tw
            orig = tw.Static.__init__
            def _cap(self_, content="", **kw):
                captured.append(str(content))
            with patch.object(tw.Static, "__init__", _cap):
                TurnWarningBanner.__init__(self, **kwargs)

    _CaptureBanner(count=3)
    assert captured, "No text captured from TurnWarningBanner"
    assert "3" in captured[0], f"Count 3 not in banner text: {captured[0]!r}"
    assert "tools" in captured[0]


def test_turn_warning_banner_omits_jump_when_no_binding():
    from unittest.mock import patch
    import textual.widgets as tw

    captured: list[str] = []

    def _cap(self_, content="", **kw):
        captured.append(str(content))

    with patch.object(tw.Static, "__init__", _cap):
        TurnWarningBanner(has_jump_binding=False)

    assert captured
    assert "press w" not in captured[0]


def test_turn_warning_banner_includes_jump_when_binding():
    from unittest.mock import patch
    import textual.widgets as tw

    captured: list[str] = []

    def _cap(self_, content="", **kw):
        captured.append(str(content))

    with patch.object(tw.Static, "__init__", _cap):
        TurnWarningBanner(has_jump_binding=True)

    assert captured
    assert "press w" in captured[0]


def test_turn_warning_banner_uses_shared_warn_prefix():
    """Banner always starts with '⚠'."""
    from unittest.mock import patch
    import textual.widgets as tw

    captured: list[str] = []

    def _cap(self_, content="", **kw):
        captured.append(str(content))

    with patch.object(tw.Static, "__init__", _cap):
        TurnWarningBanner()

    assert captured
    assert captured[0].startswith("⚠")
