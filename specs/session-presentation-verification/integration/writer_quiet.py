"""Test partial-commit notifications in a synthetic setup, not production."""
from contextlib import contextmanager
import json
import threading
from unittest.mock import patch


@contextmanager
def quiet_partial_notifications(writer, output):
    """Preserve error, stopping, and empty-queue notifications in the experiment."""
    condition = writer.condition
    original = condition.notify_all
    counts = dict(suppressed=0, delegated=0)

    def notify():
        if (threading.current_thread() is writer.thread and writer.pending
                and not writer.failed and not writer.stopping):
            counts['suppressed'] += 1
            return
        counts['delegated'] += 1
        return original()

    try:
        with patch.object(condition, 'notify_all', notify):
            yield counts
    finally:
        temporary = output.with_suffix('.tmp')
        temporary.write_text(json.dumps(counts, indent=2) + '\n', encoding='utf-8')
        temporary.replace(output)
