"""Keep interpreter shutdown pending so the signal watchdog must end this probe."""

import threading


_never_finish = threading.Event()
threading.Thread(
    target=_never_finish.wait,
    name="hup-verification-stuck-thread",
    daemon=False,
).start()
