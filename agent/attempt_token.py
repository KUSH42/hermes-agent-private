"""Attempt tokens for tool-call lifecycle events.

The executor allocates one token per invocation of one tool call and passes it
to the start and complete callbacks. Consumers compare tokens to drop stale
events after a call ID is reused. This module is the only owner of the token
format; no other module may build a token.
"""

from __future__ import annotations

import uuid


def new_attempt_token() -> str:
    """Return a new opaque attempt token."""
    return uuid.uuid4().hex
