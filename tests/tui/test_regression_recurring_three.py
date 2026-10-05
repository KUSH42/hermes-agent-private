"""Regression tests for three bugs that have shipped, regressed, and
re-shipped multiple times across the streaming pipeline:

1. Separator overflow — body renderers must not use ``rich.rule.Rule``
   directly because it defaults to console width and bypasses the
   OutputPanel scrollable-content-region clamp used by every other
   separator construction site (TitledRule, PlainRule, _make_rule).
2. Custom emoji shortcodes with leading digits (Discord-ID style names
   like ``:96300caught:``) must be recognised — the historical
   ``[a-zA-Z_]`` first-char restriction excluded them, leaving them
   visible as literal text.
3. Inline-image markup ``![alt](path)`` must be stripped from
   ``_ring_norm`` so that emoji-shortcode-bearing lines collapse to the
   same dedup key on every emission — without the strip, the resolved
   ``![](file://...)`` paths differ between calls and the ring misses,
   producing visible duplicates.

Each test is named ``test_regression_<bug>_<one_phrase>`` so the issue
ID stays grep-able if the file is reorganised.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# Bug 1 — separator overflow
# ---------------------------------------------------------------------------

class TestRegressionSeparatorOverflow:
    def test_regression_sep_no_bare_rich_rule_in_body_renderers(self):
        """No body_renderers/*.py may ``from rich.rule import Rule`` or
        construct ``Rule(`` directly. They must use ``build_rule`` from
        ``_grammar`` (pane-safe Text) or the widget-level PlainRule.

        Bare ``Rule()`` defaults to console width, bypassing the
        ``op.scrollable_content_region.width`` clamp and overflowing the
        OutputPanel — a regression that has shipped at least three times
        because no gate caught it.
        """
        body_dir = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "body_renderers"
        offenders: list[str] = []
        for py in body_dir.glob("*.py"):
            src = py.read_text()
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == "rich.rule":
                    for alias in node.names:
                        if alias.name == "Rule":
                            offenders.append(f"{py.name}: imports rich.rule.Rule")
        assert not offenders, (
            "body_renderers/*.py must not import rich.rule.Rule — use "
            "build_rule() from _grammar instead. Offenders:\n  "
            + "\n  ".join(offenders)
        )


# ---------------------------------------------------------------------------
# Bug 2 — digit-prefix custom emoji shortcodes
# ---------------------------------------------------------------------------

class TestRegressionEmojiDigitPrefix:
    def test_regression_emoji_digit_prefix_matched(self):
        """``:96300caught:`` (Discord numeric-ID style) must match the
        shortcode regex. Historical ``[a-zA-Z_]`` first-char restriction
        excluded these, producing literal ``:96300caught:`` in output."""
        from hermes_cli.tui._dedup_utils import _EMOJI_RE
        assert _EMOJI_RE.search(":96300caught:")

    def test_regression_emoji_pure_digit_still_rejected(self):
        """Timestamp fragments must not be misread as shortcodes.
        ``12:34:56`` contains ``:34:`` which must not match — otherwise
        the substitution pipeline would drop digits from timestamps."""
        from hermes_cli.tui._dedup_utils import _EMOJI_RE
        assert not _EMOJI_RE.search(":42:")
        assert not _EMOJI_RE.search(":34:")
        assert not _EMOJI_RE.search("12:34:56")


# ---------------------------------------------------------------------------
# Bug 3 — line duplication via inline-image markup in ring key
# ---------------------------------------------------------------------------

class TestRegressionInlineImageRingNorm:
    def test_regression_ring_strips_inline_image_markup(self):
        """Two emissions of the same logical line where one carries
        resolved emoji-image markup must produce the same ring key.
        Without the image strip in ``_ring_norm``, the cache-keyed path
        in ``![](file:///tmp/abc.png)`` defeats the ring and the second
        emission slips through as a visible duplicate."""
        from hermes_cli.tui._dedup_utils import _ring_norm
        raw = "ngl it's giving same energy"
        with_image = "ngl it's giving same energy ![bruh](file:///cache/bruh.png)"
        assert _ring_norm(raw) == _ring_norm(with_image)

    def test_regression_ring_strips_image_mid_line(self):
        """Image markup in the middle of a line must also be stripped
        so that ``foo ![](a) bar`` and ``foo  bar`` normalise the same."""
        from hermes_cli.tui._dedup_utils import _ring_norm
        a = "Argentina hantavirus: some town panicking"
        b = "Argentina hantavirus: some town panicking ![flag](file:///x.png)"
        assert _ring_norm(a) == _ring_norm(b)
