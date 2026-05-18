"""MDTYPE spec tests — bullet em-dash normalisation, nested indent, placeholder contrast."""

import re

from agent.rich_output import apply_block_line, apply_inline_markdown
from hermes_cli.tui.response_flow import _detect_list_cont_indent, _apply_cont_indent_ansi


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _strip_ansi(s: str) -> str:
    return _ANSI_RE.sub("", s)


def _wcag_ratio(fg_hex: str, bg_hex: str) -> float:
    """WCAG 2.1 §1.4.3 contrast ratio. Inputs are 6-char hex strings (with or without '#')."""
    def lum(hex6: str) -> float:
        rgb = [int(hex6[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        rgb_lin = [
            (c / 12.92) if c <= 0.03928 else (((c + 0.055) / 1.055) ** 2.4)
            for c in rgb
        ]
        return 0.2126 * rgb_lin[0] + 0.7152 * rgb_lin[1] + 0.0722 * rgb_lin[2]
    fg = lum(fg_hex.lstrip("#"))
    bg = lum(bg_hex.lstrip("#"))
    L1, L2 = max(fg, bg), min(fg, bg)
    return (L1 + 0.05) / (L2 + 0.05)


class TestBulletSeparator:
    def test_dash_title_rewritten_to_colon(self):
        out = _strip_ansi(apply_block_line("- **Foo** — bar"))
        assert "Foo: bar" in out
        assert "Foo — bar" not in out

    def test_colon_title_unchanged(self):
        out = _strip_ansi(apply_block_line("- **Foo**: bar"))
        assert "Foo: bar" in out

    def test_em_dash_inside_body_preserved(self):
        out = _strip_ansi(apply_block_line("- **Foo** — bar — baz"))
        assert "Foo: bar" in out
        assert "bar — baz" in out

    def test_em_dash_inside_title_collapses_into_bold(self):
        out = _strip_ansi(apply_block_line("- **Foo — bar** — baz"))
        assert "Foo — bar" in out
        assert ": baz" in out


class TestNestedIndent:
    def test_plain_nested_bullets_use_four_space_indent(self):
        parent = _strip_ansi(apply_block_line("- parent"))
        child = _strip_ansi(apply_block_line("  - child"))
        grand = _strip_ansi(apply_block_line("    - grandchild"))
        assert parent.startswith("• parent")
        assert child.startswith("    ◦ child")
        assert grand.startswith("        ▸ grandchild")

    def test_nested_task_list_uses_four_space_indent(self):
        task = _strip_ansi(apply_block_line("- [ ] task"))
        sub = _strip_ansi(apply_block_line("  - [x] subtask"))
        assert task.startswith("• ○ task")
        assert sub.startswith("    ◦ ✓ subtask")

    def test_top_level_bullet_unindented(self):
        out = _strip_ansi(apply_block_line("- top"))
        assert out.startswith("• top")
        assert not out.startswith(" ")


class TestPlaceholderContrast:
    def test_placeholder_contrast_meets_aa(self):
        from hermes_cli.skin_engine import _bundled_default_payload

        cv = _bundled_default_payload().component_vars
        assert "cursor-placeholder" in cv, "cursor-placeholder token missing from default skin"
        assert "app-bg" in cv, "app-bg token missing from default skin"
        fg_hex = cv["cursor-placeholder"]
        bg_hex = cv["app-bg"]
        ratio = _wcag_ratio(fg_hex, bg_hex)
        assert ratio >= 4.5, f"contrast {ratio:.2f}:1 below AA 4.5:1 (fg={fg_hex} bg={bg_hex})"


def _col(line: str) -> int:
    """Leading-space count of a line after ANSI stripping."""
    stripped = _ANSI_RE.sub("", line)
    return len(stripped) - len(stripped.lstrip())


class TestQuotedTitleIndent:
    """RND-2: smart-quoted numbered-list titles must not drift continuation indent."""

    def test_continuation_indent_plain_vs_quoted_title_identical(self):
        plain_indent = _detect_list_cont_indent("1. plain title\n")
        quoted_indent = _detect_list_cont_indent('2. “Trump is ‘bored’”\n')
        assert plain_indent == quoted_indent, (
            f"indent drift: plain={plain_indent!r} quoted={quoted_indent!r}"
        )

    def test_apply_cont_indent_does_not_grow_with_quote_in_title(self):
        indent = _detect_list_cont_indent("1. plain\n")
        assert indent  # non-empty
        plain_line = apply_inline_markdown("1. plain title with extra words to force wrap")
        quoted_line = apply_inline_markdown('2. “Trump is ‘bored’” with extra words to force wrap')
        wrapped_plain = _apply_cont_indent_ansi(plain_line, indent, width=20)
        wrapped_quoted = _apply_cont_indent_ansi(quoted_line, indent, width=20)
        lines_plain = wrapped_plain.split("\n")
        lines_quoted = wrapped_quoted.split("\n")
        if len(lines_plain) > 1 and len(lines_quoted) > 1:
            assert _col(lines_plain[1]) == _col(lines_quoted[1]), (
                f"indent drift on wrapped continuation: plain col={_col(lines_plain[1])} "
                f"quoted col={_col(lines_quoted[1])}"
            )

    def test_screenshot_repro_item2_bullets_align_with_other_items(self):
        items = [
            "1. plain title words",
            '2. “Trump is ‘bored’” something',
            "3. another plain title here",
            "4. ( something ) more words",
        ]
        indents = [_detect_list_cont_indent(item + "\n") for item in items]
        assert indents[0] == indents[1] == indents[2] == indents[3], (
            f"indent mismatch across items: {indents}"
        )


# ---------------------------------------------------------------------------
# AUD7-MD helpers
# ---------------------------------------------------------------------------

def _make_live_widget(buf: str, animating: bool = False):
    """Construct a LiveLineWidget with _buf set, bypassing on_mount."""
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    w = LiveLineWidget()
    w._buf = buf
    w._animating = animating
    w._tw_cursor = False
    w._tw_enabled = False
    w._blink_timer = None
    w._blink_visible = True
    return w


# ---------------------------------------------------------------------------
# H-MD-1: bullets flat in LiveLineWidget.render()
# ---------------------------------------------------------------------------

class TestHmd1Bullets:
    def test_live_line_widget_render_applies_block_styling(self) -> None:
        w = _make_live_widget("- hello")
        result = w.render()
        assert "•" in str(result)

    def test_live_line_widget_render_applies_inline_markdown(self) -> None:
        from rich.text import Text
        w = _make_live_widget("some **bold** text")
        result = w.render()
        assert isinstance(result, Text)
        # Bold span must be present
        assert any(getattr(s.style, "bold", False) for s in result._spans)

    def test_live_line_widget_render_partial_dash_falls_through(self) -> None:
        from rich.text import Text
        w = _make_live_widget("- ite")
        result = w.render()
        assert isinstance(result, Text)

    def test_live_line_widget_render_empty_buf_returns_empty_text(self) -> None:
        from rich.text import Text
        w = _make_live_widget("")
        result = w.render()
        assert isinstance(result, Text)
        assert str(result) == ""

    def test_dispatch_prose_bullet_emits_glyph(self) -> None:
        # Committed path: apply_block_line already converts "- " to "• "
        out = _strip_ansi(apply_block_line("- world"))
        assert "•" in out
        assert "- " not in out

    def test_bullet_indent_visible(self) -> None:
        out = _strip_ansi(apply_block_line("  - child"))
        assert "◦" in out or "•" in out  # nested uses ◦
        assert out.startswith("    ")  # 4-space indent for level-2

    def test_streaming_bullet_matches_committed_bullet_output(self) -> None:
        buf = "- hello"
        streaming = str(_make_live_widget(buf).render())
        committed = _strip_ansi(apply_block_line(buf))
        assert "•" in streaming
        assert "•" in committed

    def test_regression_h_md_1_bullets_not_flat(self) -> None:
        # Regression: "- " must NOT appear literally in streaming render output
        w = _make_live_widget("- SOME ITEM")
        result = str(w.render())
        assert "- " not in result
        assert "•" in result


# ---------------------------------------------------------------------------
# M-MD-2: headings (discovery confirmed: # markers are consumed and styled)
# ---------------------------------------------------------------------------

class TestMmd2Headings:
    def test_heading_h1_emits_heading_style(self) -> None:
        from rich.text import Text
        w = _make_live_widget("# Hello")
        result = w.render()
        assert isinstance(result, Text)
        assert "#" not in str(result)
        assert len(result._spans) > 0  # styled

    def test_heading_h2_emits_smaller_heading_style(self) -> None:
        from rich.text import Text
        h1 = _make_live_widget("# Title").render()
        h2 = _make_live_widget("## Section").render()
        # Both styled but differently
        assert len(h1._spans) > 0
        assert len(h2._spans) > 0
        assert h1._spans[0].style != h2._spans[0].style

    def test_caps_without_hash_renders_plain(self) -> None:
        from rich.text import Text
        w = _make_live_widget("BREAKFAST BULLETIN")
        result = w.render()
        assert isinstance(result, Text)
        # No heading-level style: same text as input
        assert "BREAKFAST BULLETIN" in str(result)

    def test_regression_m_md_2_heading_marker_consumed(self) -> None:
        w = _make_live_widget("# THE BREAKFAST BULLETIN")
        result = w.render()
        assert "#" not in str(result)
        assert "THE BREAKFAST BULLETIN" in str(result)
        assert len(result._spans) > 0


# ---------------------------------------------------------------------------
# L-MD-3: emoji-prefixed lines (auto-covered by H-MD-1 for dash-prefixed)
# ---------------------------------------------------------------------------

class TestLmd3EmojiPrefix:
    def test_emoji_bullet_with_dash_renders_as_bullet(self) -> None:
        w = _make_live_widget("- 🟢 ITEM")
        result = w.render()
        assert "•" in str(result)
        assert "🟢" in str(result)

    def test_emoji_without_dash_renders_as_plain_prose(self) -> None:
        w = _make_live_widget("🟢 ITEM")
        result = w.render()
        assert "•" not in str(result)
        assert "🟢" in str(result)
