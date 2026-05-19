"""Regression: _ring_norm must collapse leading/internal whitespace differences.

Bug pattern observed in the rendered TUI: a paragraph block led by a registered
emoji shortcode (e.g. ":jensen:") got committed via the inline-image path with
the shortcode intact in plain text; a second copy of the same paragraph was
emitted with the shortcode replaced by leading whitespace (indented). The ring
key for the two variants differed because:

  - The first variant normalised to " JENSEN'S MONEY..." (one residual space
    after stripping ":jensen:" from the head).
  - The second variant normalised to "   JENSEN'S MONEY..." (the original
    indent, untouched by the trailing-only rstrip).

Same root cause for mid-line shortcodes: stripping ":clownpepe:" leaves two
spaces between adjacent words, while the duplicate variant has four spaces
where the shortcode was — no normalisation collapsed those.

Fix: _strip_trailing_emoji_shortcodes uses .strip() (both sides), and _ring_norm
collapses internal whitespace runs to single spaces.
"""
from hermes_cli.tui._dedup_utils import _ring_norm


def test_ring_norm_collapses_leading_shortcode_vs_indent():
    a = ":jensen: JENSEN'S MONEY PRINTER STRIKES AGAIN"
    b = "   JENSEN'S MONEY PRINTER STRIKES AGAIN"
    assert _ring_norm(a) == _ring_norm(b)


def test_ring_norm_collapses_midline_shortcode_vs_spaces():
    a = "sheet :clownpepe: let me fix rq"
    b = "sheet    let me fix rq"
    assert _ring_norm(a) == _ring_norm(b)


def test_ring_norm_collapses_trailing_shortcode_vs_indent():
    a = "FOO BAR :tada:"
    b = "   FOO BAR"
    assert _ring_norm(a) == _ring_norm(b)


def test_ring_norm_preserves_distinct_lines():
    a = "one line"
    b = "totally different"
    assert _ring_norm(a) != _ring_norm(b)


def test_ring_norm_idempotent():
    a = ":jensen: HEADING"
    assert _ring_norm(_ring_norm(a)) == _ring_norm(a)
