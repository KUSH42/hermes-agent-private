"""Process garbage-collection policy (THQ-D13)."""
import gc
import logging

_log = logging.getLogger(__name__)


def freeze_startup_heap():
    """Move the objects that exist after startup out of full collections.

    A generation 2 collection scans every tracked object, and startup objects live for the whole
    session. Call once only: a freeze after a history load would keep the reference cycles of
    unloaded widgets forever.
    """
    gc.freeze()
    _log.debug("Froze %d startup objects", gc.get_freeze_count())


def release_startup_heap():
    """Return frozen objects to collection, so a process that outlives the app can free them."""
    gc.unfreeze()
