"""Remove only the new immediate follow to verify the pinned paint guard."""


def pytest_runtest_call(item):
    from hermes_cli.tui.widgets.output_panel import OutputPanel
    original = OutputPanel._follow_pinned

    def follow(self, generation, *, animate=False):
        # Keep the deferred follow; remove only the direct restore_anchor call.
        import sys
        if sys._getframe(1).f_code.co_name == "restore_anchor":
            return
        return original(self, generation, animate=animate)

    OutputPanel._follow_pinned = follow
    item._no_follow_original = original


def pytest_runtest_teardown(item):
    from hermes_cli.tui.widgets.output_panel import OutputPanel
    OutputPanel._follow_pinned = item._no_follow_original
