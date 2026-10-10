"""Turn beacon: mark that an agent turn is running, for external idle watchers.

While a turn runs, one file ``<HERMES_HOME>/active_turns/<pid>-<uuid>`` exists.
An external watcher (for example one that stops an idle RunPod pod) treats a
file whose PID is alive as "agent busy". This module is the only owner of the
directory name and the file name format.
"""

from __future__ import annotations

import contextlib
import logging
import os
import uuid
from pathlib import Path
from typing import Iterator

from hermes_constants import get_hermes_home

_log = logging.getLogger(__name__)

BEACON_DIR_NAME = "active_turns"


def beacon_dir() -> Path:
    return get_hermes_home() / BEACON_DIR_NAME


@contextlib.contextmanager
def turn_beacon() -> Iterator[None]:
    """Create a beacon file for the duration of one turn.

    A filesystem failure must not break the turn, so errors are logged and
    the turn proceeds without a beacon.
    """
    path = beacon_dir() / f"{os.getpid()}-{uuid.uuid4().hex}"
    created = False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        created = True
    except OSError:
        _log.warning("cannot create turn beacon %s", path, exc_info=True)
    try:
        yield
    finally:
        if created:
            try:
                path.unlink()
            except FileNotFoundError:
                pass  # already removed by a cleanup; the beacon is gone either way
            except OSError:
                _log.warning("cannot remove turn beacon %s", path, exc_info=True)
