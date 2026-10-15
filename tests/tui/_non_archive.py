"""Test-only route to the non-archive display path until the OHM follow-up deletes it."""
from unittest.mock import MagicMock

from hermes_cli.tui.app import HermesApp


def make_non_archive_app(cli=None) -> HermesApp:
    """HermesApp whose transcript service skips archive capture (OHM-4)."""
    if cli is None:
        cli = MagicMock()
        cli.config = {"display": {}}
    app = HermesApp(cli=cli)
    service = app._svc_transcript
    service.enabled = False
    service.ready = True   # preflight returns early when not enabled (transcript.py:548-549)
    return app
