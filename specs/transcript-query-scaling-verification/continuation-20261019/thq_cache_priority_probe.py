"""Test whether overscan cache eviction causes recurring slow seeks."""
from collections import OrderedDict


def pytest_configure(config):
    from hermes_cli.tui.transcript.window import TranscriptWindowController

    initialize = TranscriptWindowController.__init__
    seek = TranscriptWindowController.seek

    class RequestedCache(OrderedDict):
        def popitem(self, last=True):
            if not last:
                key = next((key for key in self if key[0] not in self.requested), None)
                if key is not None:
                    return key, self.pop(key)
            return super().popitem(last=last)

    def initialize_cache(self, *args, **kwargs):
        initialize(self, *args, **kwargs)
        self.cached_views = RequestedCache(self.cached_views)
        self.cached_views.requested = set()

    async def requested_seek(self, entry_id, *args, **kwargs):
        # This diagnostic uses two synthetic targets; production needs bounded ownership.
        self.cached_views.requested.add(entry_id)
        return await seek(self, entry_id, *args, **kwargs)

    TranscriptWindowController.__init__ = initialize_cache
    TranscriptWindowController.seek = requested_seek
