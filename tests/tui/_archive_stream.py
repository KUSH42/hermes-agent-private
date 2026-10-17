"""Archive-display helpers: stream output and read the resulting archive entries."""
from __future__ import annotations

from types import SimpleNamespace

from tests.tui.test_transcript_panel_integration import produce, settle


def source(entry) -> str:
    """Return the text the archive entry shows, without display marks."""
    return "".join(segment["text"] for segment in entry.segments)


def kind(entry) -> str | None:
    return entry.descriptor["metadata"].get("projection_kind")


def turn_entries(ctx, projection: str | None = None) -> list:
    """Archive entries of the turn in order, without the user message."""
    views = sorted(ctx.window.views.values(), key=lambda view: view.descriptor["entry_seq"])
    return [view for view in views
            if view.descriptor["kind"] != "user" and (projection is None or kind(view) == projection)]


def turn_prose(ctx) -> str:
    return "\n".join(source(entry) for entry in turn_entries(ctx, "prose"))


def reasoning_entries(ctx) -> list:
    """Archive entries that carry reasoning text, in order."""
    return [entry for entry in turn_entries(ctx)
            if entry.descriptor["metadata"].get("channel") == "reasoning"]


def reasoning_text(ctx) -> list[str]:
    return [source(entry) for entry in reasoning_entries(ctx)]


def context(app, pilot):
    return SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                           window=app._output_panel.history_window)


async def stream(app, pilot, chunks, *, end: bool = True):
    """Start a user turn, stream chunks through the archive, and return the context."""
    ctx = context(app, pilot)
    await produce(ctx, app.echo_user_message, "Synthetic question")
    app.agent_running = True
    for chunk in chunks:
        await produce(ctx, app.write_output, chunk)
    if end:
        await produce(ctx, app.flush_output)
        app.agent_running = False
    await settle(ctx)
    return ctx


def stored_prose(ctx) -> str:
    """Return all prose of the session from the store, including entries the window unloaded."""
    store = ctx.service.store
    page = store.page_entries(store.session_id, None, "forward", 1000, 1 << 20)
    texts = []
    for record in page.records:
        if record["kind"] == "user" or record["metadata"].get("projection_kind") != "prose":
            continue
        segments = store.read_segments(record["entry_id"], record["current_revision"], None, 1 << 20)
        texts.append("".join(segment["text"] for segment in segments.records))
    return "\n".join(texts)
