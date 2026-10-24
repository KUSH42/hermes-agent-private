"""Test-process probes for cold seeks; diagnostic only, not production designs.

THQ_PROBES is a comma-separated set:
  theme  - memoize CSS variables per theme name and Pygments lexers per name
  css    - memoize CSS variables per theme name, as HermesApp memoizes them
  lexer  - memoize Pygments lexers per name
  batch  - hold one Textual batch across each reconcile pass
"""
import functools
import os


def pytest_configure(config):
    probes = set(filter(None, os.environ.get("THQ_PROBES", "").split(",")))
    if probes & {"theme", "css"}:
        from textual.app import App

        variables = App.get_css_variables
        memo = {}

        def cached_variables(self):
            key = (id(self), self.theme)
            if key not in memo:
                memo[key] = variables(self)
            return memo[key]

        App.get_css_variables = cached_variables
    if probes & {"theme", "lexer"}:
        import rich.syntax
        rich.syntax.get_lexer_by_name = functools.lru_cache(maxsize=64)(rich.syntax.get_lexer_by_name)
    if "batch" in probes:
        from hermes_cli.tui.transcript.window import TranscriptWindowController

        reconcile = TranscriptWindowController.reconcile

        restore = TranscriptWindowController.restore_anchor
        held = {}

        def release(self):
            if held.pop(id(self), False):
                self.panel.app._end_batch()

        async def batched(self):
            self.panel.app._begin_batch()
            held[id(self)] = True
            try:
                return await reconcile(self)
            finally:
                release(self)

        async def restore_after_batch(self, anchor, *, mounted_cache=False, **kwargs):
            # The final restore measures painted geometry; end the pass batch first.
            if not mounted_cache:
                release(self)
            return await restore(self, anchor, mounted_cache=mounted_cache, **kwargs)

        TranscriptWindowController.reconcile = batched
        TranscriptWindowController.restore_anchor = restore_after_batch
