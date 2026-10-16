"""Reserve named live shell components before constructing their widgets."""
from __future__ import annotations

from dataclasses import dataclass, asdict, replace
from contextlib import contextmanager
import json
import logging

_log = logging.getLogger(__name__)

from textual.widgets import Button, Static

from .resources import CapacityError, CAPACITY_TEXT, utf8_size
from .policy import encoded_size


@contextmanager
def archived_arguments(service, source_id):
    """Hold argument-read capacity until the explicit retry releases its input."""
    endpoint = service.store.source_extent(source_id)
    if endpoint is None:
        raise ValueError("Archive arguments unavailable")
    charge = service.ledger.reserve("retry-arguments", endpoint * 4 + service.policy.read_page_bytes)
    parts, page, text, arguments = [], None, "", None
    try:
        offset = 0
        while offset < endpoint:
            page = service.store.read_source_bounded(source_id, offset, service.policy.read_page_bytes, end_byte=endpoint)
            if page.status != "ok" or not page.records:
                raise ValueError("Archive arguments unavailable")
            parts.extend(record["text"] for record in page.records)
            offset = page.cursor
        text = "".join(parts)
        arguments = json.loads(text)
        if not isinstance(arguments, dict):
            raise ValueError("Archive arguments must be an object")
        yield arguments
    finally:
        parts.clear()
        page, text, arguments = None, "", None
        charge.release()

# Owners are the compose methods named below. These are component contracts,
# not estimates derived from transcript length or rendered text.
MESSAGE_SLOTS = ("panel", "response-rule", "response-block", "prose-log", "lazy-copy-button")
USER_SLOTS = ("panel", "echo")
REASONING_SLOTS = ("panel", "collapsed-stub", "reasoning-log", "live-line")
BASH_SLOTS = ("block", "header", "status", "controls", "scroll", "body")
TOOL_SLOTS = (
    "panel", "header", "collapsed-strip", "body-pane", "footer-pane", "hint-row",
    "footer-content", "artifact-row", "action-row", "streaming-block", "tool-body",
    "args-row", "microcopy", "body-log", "stderr-tail", "top-omission-bar",
    "top-label", "top-cap-label", "top-all", "top-page", "top-more",
    "bottom-omission-bar", "bottom-label", "bottom-cap-label", "bottom-all",
    "bottom-reset", "bottom-up", "bottom-down", "bottom-more", "tail", "skeleton",
)
SHELL_SLOTS = {"message": MESSAGE_SLOTS, "user": USER_SLOTS,
               "reasoning": REASONING_SLOTS, "bash": BASH_SLOTS,
               "tool": TOOL_SLOTS, "write": TOOL_SLOTS + ("writing-progress",)}


@dataclass
class LiveShellLease:
    reservation: object

    def construct(self, factory, *args, **kwargs):
        try:
            widget = factory(*args, **kwargs)
            widget._history_live_lease = self
            return widget
        except BaseException:
            # Construction failed; no widget can retain this lease.
            self.release()
            raise

    def reserve_children(self, count, payload_bytes=0):
        reservation = self.reservation.ledger.reserve("live-controls", payload_bytes, widgets=count)
        return reservation

    def release(self):
        self.reservation.release()


def reserve_shell(service, kind, *, images=0, payload_bytes=0):
    """Reserve the known compose contract before the shell factory runs."""
    if not service.enabled:
        return None
    slots = SHELL_SLOTS.get(kind)
    if slots is None:
        raise CapacityError(CAPACITY_TEXT)
    count = len(slots) + (kind == "user" and images > 0)
    return LiveShellLease(service.ledger.reserve("live-" + kind, payload_bytes, widgets=count))


def shell_lease(widget):
    while widget is not None:
        lease = getattr(widget, "_history_live_lease", None) or getattr(widget, "_history_render_owner", None)
        if lease is not None:
            return lease
        widget = getattr(widget, "parent", None)
    return None


def release_live_shell(widget):
    lease = getattr(widget, "_history_live_lease", None)
    if lease is not None:
        lease.release()
        widget._history_live_lease = None


def resolve_body(shell):
    """Resolve a live archive host after the shell composes its body."""
    body = getattr(shell, "_body_pane", None)
    if body is None and type(shell).__name__ == "UserMessagePanel":
        body = shell
    if body is None and type(shell).__name__ == "BashOutputBlock":
        body = getattr(getattr(shell, "_body", None), "parent", None)
    return body


async def detach_live_shell(widget):
    """Keep the charge until Textual acknowledges subtree removal."""
    await widget.remove()
    release_live_shell(widget)


class ButtonLease:
    def __init__(self, reservation, count):
        self.reservation, self.remaining = reservation, count

    def release_one(self):
        self.remaining -= 1
        if self.remaining == 0:
            self.reservation.release()


class BudgetButton(Button):
    """Release the dynamic-control charge when Textual detaches the button."""
    def __init__(self, *args, history_buttons=None, **kwargs):
        self._history_buttons = history_buttons
        super().__init__(*args, **kwargs)

    # il-super-chain-1-exempt: Static has no parent unmount hook to chain.
    def on_unmount(self):
        group, self._history_buttons = self._history_buttons, None
        if group is not None:
            group.release_one()


def reserve_buttons(parent, count, payload_bytes=0):
    lease = shell_lease(parent)
    if lease is None or count == 0:
        return None
    return ButtonLease(lease.reserve_children(count, payload_bytes), count)


def bounded_summary(summary, policy):
    """Keep outcome evidence and references within one metadata record."""
    if summary is None:
        return None
    # The root reserves one metadata-sized workspace before calling this helper.
    budget = policy.descriptor_metadata_bytes
    def clip(value, limit):
        # Four bytes per code point bounds UTF-8 without allocating an encoder copy.
        return value[:limit // 4] if value else value
    result = replace(summary, primary=clip(summary.primary, budget // 8),
                     stderr_tail=summary.stderr_tail[-budget // 16:],
                     chips=(), actions=(), artifacts=())
    for field_name in ("chips", "actions", "artifacts"):
        accepted = []
        for item in getattr(summary, field_name):
            if field_name == "actions" and item.kind.startswith("copy_"):
                item = replace(item, payload=None, payload_truncated=bool(item.payload))
            # Reject huge non-copy locators; partial paths cannot be used safely.
            values = asdict(item)
            if any(isinstance(value, str) and len(value) > budget // 4 for value in values.values()):
                continue
            candidate = replace(result, **{field_name: tuple(accepted) + (item,)})
            if encoded_size(asdict(candidate)) > budget:
                break
            accepted.append(item)
            result = candidate
    if encoded_size(asdict(result)) > budget:
        result = replace(result, primary=None, stderr_tail="", chips=(), actions=(), artifacts=())
    return result


_FRAME_TEXT_SLOTS = ("frame", "header", "body")
RENDERER_SLOTS = {
    "ReadFileRenderer": ("log",),
    "CodeRenderer": _FRAME_TEXT_SLOTS,
    "TableRenderer": _FRAME_TEXT_SLOTS,
    "LogRenderer": _FRAME_TEXT_SLOTS,
    "FallbackRenderer": _FRAME_TEXT_SLOTS,
    "ShellOutputRenderer": _FRAME_TEXT_SLOTS,
    "EmptyStateRenderer": ("frame", "header"),
    "JsonRenderer": ("frame", "header", "collapse", "summary", "syntax"),
    "SearchRenderer": ("frame", "search-list", "sticky-header", "search-footer"),
    "WebSearchRenderer": ("log",),
    "WebExtractRenderer": ("log",),
    "BinaryRenderer": ("log",),
    "SkillRenderer": ("log",),
    "BrowserConsoleRenderer": ("log",),
    "BrowserNavigateRenderer": ("log",),
    "BrowserSnapshotRenderer": ("log",),
    # Streaming-tier renderers keep the default build_widget: one CopyableRichLog.
    "ShellRenderer": ("log",),
    "StreamingCodeRenderer": ("log",),
    "FileRenderer": ("log",),
    "StreamingSearchRenderer": ("log",),
    "WebRenderer": ("log",),
    "AgentRenderer": ("log",),
    "TextRenderer": ("log",),
    "MCPBodyRenderer": ("log",),
    "PlainBodyRenderer": ("log",),
}
# DiffRenderer._build_diff_container creates at most this _HunkHeader subtree
# for each input line. Other line paths produce a single Static.
_DIFF_LINE_SLOTS = ("hunk-header", "hunk-summary", "hunk-body")


def renderer_widget_limit(renderer):
    name = type(renderer).__name__
    if name == "DiffRenderer":
        text = renderer.payload.output_raw or ""
        # splitlines creates copies already covered by the renderer payload lease.
        return len(_FRAME_TEXT_SLOTS) + len(_DIFF_LINE_SLOTS) * len(text.splitlines())
    slots = RENDERER_SLOTS.get(name)
    if slots is None:
        raise CapacityError(CAPACITY_TEXT)
    return len(slots)


def build_renderer_widget(parent, renderer, **kwargs):
    """Reserve the complete replacement tree before its renderer allocates it."""
    lease = shell_lease(parent)
    if lease is None:
        return renderer.build_widget(**kwargs)
    if lease.reservation.released:
        raise CapacityError(CAPACITY_TEXT)
    expanded = 0
    if type(renderer).__name__ == "JsonRenderer":
        try:
            expanded = renderer.history_pretty_bytes(lease.reservation.ledger.available_bytes // 2) * 2
        except (json.JSONDecodeError, ValueError):
            _log.debug("History fallback preserves the current view", exc_info=True)
            # The renderer owns the existing parse-failure display for invalid JSON.
            expanded = 0
    reservation = lease.reserve_children(renderer_widget_limit(renderer), expanded)
    try:
        widget = renderer.build_widget(**kwargs)
        widget._history_render_reservation = reservation
        return widget
    except BaseException:
        # No replacement subtree can retain capacity after a failed factory.
        reservation.release()
        raise


def release_renderer_widget(widget):
    reservation = getattr(widget, "_history_render_reservation", None)
    if reservation is not None:
        reservation.release()
        widget._history_render_reservation = None


class BudgetStatic(Static):
    # il-super-chain-1-exempt: Static has no parent unmount hook to chain.
    def on_unmount(self):
        release_renderer_widget(self)


def reserve_components(parent, slots, payload_bytes=0):
    lease = shell_lease(parent)
    if lease is None:
        return None
    if lease.reservation.released:
        raise CapacityError(CAPACITY_TEXT)
    return lease.reserve_children(len(slots), payload_bytes)
