"""Stand-in app for _NotifyListener tests.

_NotifyListener requires an app (THR2-12/H-AL-3) and marshals events with
app.call_from_thread. This stand-in runs the callback at once, so tests can
check socket delivery and parsing without a running Textual app.
"""


class InlineCallApp:
    def call_from_thread(self, fn, *args, **kwargs):
        return fn(*args, **kwargs)

    def _flash_hint(self, *args, **kwargs):
        pass
