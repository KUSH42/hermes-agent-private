"""Remove one safety mechanism without editing the candidate runtime."""
import os


def pytest_sessionstart(session):
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    mutation = os.environ['TPC_MUTATION']
    if mutation == 'checkpoint':
        async def no_checkpoint(self):
            return self._publication_current()
        TranscriptWindowController._paint_checkpoint = no_checkpoint
    elif mutation == 'follow':
        from hermes_cli.tui.widgets.output_panel import OutputPanel
        OutputPanel._follow_pinned = lambda self, generation, **kwargs: None
    elif mutation == 'target':
        def no_destination_compensation(self, valid):
            publication = self._seek_publication
            if publication is not None:
                publication.published = True
        TranscriptWindowController._commit_target_publication = no_destination_compensation
    else:
        raise ValueError(mutation)
