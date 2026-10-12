"""OSC sequence writer — routes through Textual's driver when available (SVC3-8).

Use ``write_osc`` instead of ``os.write(sys.stdout.fileno(), seq)`` at all OSC
call sites. Prefers ``app._driver.write()`` (the thread-serialized WriterThread
path) over a direct ``os.write`` when an app is provided. Falls back to
``os.write`` for headless / pre-startup paths.
"""
from __future__ import annotations

import os
import sys


def write_osc(seq: bytes | str, *, app: object = None) -> bool:
    """Write an OSC sequence, preferring the Textual driver when available.

    Uses ``app._driver.write()`` (the thread-safe WriterThread path) rather
    than ``os.write()`` or ``_driver._file.write()`` directly. Falls back to
    ``os.write()`` when no driver is available (headless / pre-startup).

    Returns True if the sequence was written successfully, False if both paths failed.
    L-ST-8: return value lets callers (osc52.write) propagate success/failure.

    Args:
        seq:  The raw OSC byte sequence or str to emit. str values are
              encoded as latin-1 when passed to os.write directly.
        app:  Textual App instance (optional). When provided, the driver's
              public ``write()`` method is used so writes are serialised through
              the WriterThread.
    """
    if app is not None:
        driver = getattr(app, "_driver", None)
        if driver is not None and hasattr(driver, "write"):
            try:
                str_seq = seq.decode("latin-1") if isinstance(seq, bytes) else seq
                driver.write(str_seq)
                return True
            except Exception:  # il-ex-1-exempt: falls back to os.write below
                pass
    _seq_bytes = seq if isinstance(seq, bytes) else seq.encode("latin-1")
    try:
        os.write(sys.stdout.fileno(), _seq_bytes)
        return True
    except OSError:  # il-ex-1-swallow: stdout closed / non-tty fallback is best-effort
        return False
