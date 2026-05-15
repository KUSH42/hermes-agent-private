"""Tool-panel shared helpers.

TB5-2: _block_alive() guard for post-mount_static _block access.
"""
from __future__ import annotations


def _block_alive(parent: object) -> bool:
    """Return True if parent._block is a live, completed streaming block.

    After BodyPane.mount_static replaces the streaming block with a static
    widget, _replaced is set to True on the old block before parent._block
    is reassigned.  Any caller that reads parent._block.*  must check this
    guard to avoid reading stale state from the replaced block.
    """
    b = getattr(parent, "_block", None)
    return (
        b is not None
        and not getattr(b, "_replaced", False)
        and getattr(b, "_completed", False)
    )
