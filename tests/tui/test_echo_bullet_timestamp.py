"""display.timestamps: the user echo bullet shows its send time as dim HH:MM."""
import datetime

from hermes_cli.tui.widgets.message_panel import _EchoBullet


def _bullet(message: str, show: bool) -> _EchoBullet:
    b = _EchoBullet(message)
    b._sent_at = datetime.datetime(2026, 10, 11, 9, 5)
    b._show_timestamp = show
    return b


def test_timestamp_off_by_default_keeps_echo_unchanged():
    """Opt-in toggle: users who did not enable it must see no change."""
    assert "09:05" not in _bullet("hello", False).render().plain


def test_timestamp_on_appends_hhmm_after_single_line():
    """The time tells the user when a message was sent in a long scrollback."""
    assert _bullet("hello", True).render().plain == "● hello 09:05"


def test_timestamp_on_sits_after_first_line_when_multiline_expanded():
    """Time must label the message head, not trail the '▴ collapse' hint."""
    b = _bullet("a\nb", True)
    b._expanded = True
    plain = b.render().plain
    assert plain.startswith("● a 09:05\n")
    assert plain.endswith("▴ collapse")
