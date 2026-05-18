"""Standalone SDF splash runner — pre-TUI animation via direct stdout writes.

No Textual dependency. Runs before HermesApp.run() in cli.py.
"""
from __future__ import annotations

import logging
import shutil
import sys
import threading
import time
from typing import TYPE_CHECKING

from hermes_cli.tui.sdf_morph import SDFBaker, SDFMorphEngine

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    pass


def run_sdf_splash(cfg: object) -> None:
    """Blocking. Runs before Textual starts. Direct stdout rendering.

    cfg is a SdfSplashConfig dataclass (or duck-typed object) with:
        text, hold_ms, morph_ms, render_mode, color, total_duration_s
    """
    text = getattr(cfg, "text", "HERMES")
    hold_ms = float(getattr(cfg, "hold_ms", 400))
    morph_ms = float(getattr(cfg, "morph_ms", 600))
    render_mode = getattr(cfg, "render_mode", "dissolve")
    color = getattr(cfg, "color", "#00ff66")  # il-hex-1-exempt: animation color parameter default — not skin-controlled
    total_duration_s = float(getattr(cfg, "total_duration_s", 5.0))

    tw, th = shutil.get_terminal_size((80, 24))
    canvas_w, canvas_h = tw, max(th - 2, 4)

    _font = int(getattr(cfg, "sdf_font_size", 96))
    baker = SDFBaker(font_size=_font)
    bake_done = threading.Event()
    bake_exc: list[BaseException] = []

    def _bake() -> None:
        try:
            baker.bake(text)
        except BaseException as e:  # il-ex-1-route: captured for caller to inspect via bake_exc
            bake_exc.append(e)
        finally:
            bake_done.set()

    t = threading.Thread(target=_bake, daemon=True)
    t.start()
    # SKN2-9: read bake timeout from cfg so tests and callers can override the 10s default.
    _bake_timeout = float(getattr(cfg, "sdf_bake_timeout_s", 10.0))
    if not bake_done.wait(timeout=_bake_timeout):
        # Font load timed out — skip splash entirely.
        _log.warning("sdf_splash: baker.bake timed out; skipping splash")
        return
    if bake_exc:
        _log.warning("sdf_splash: baker.bake failed: %s", bake_exc[0])
        return
    # SKN3-2: SDFBaker.bake swallows its own TimeoutError and sets self.failed
    # without raising.  bake_done.set() still fires from the finally block, so
    # the wait above succeeds and bake_exc stays empty.  Probe failed before
    # proceeding.
    if baker.failed.is_set():
        _log.warning("sdf_splash: baker reported failed (likely internal timeout); skipping splash")
        return
    if not baker.ready.is_set():
        # Defensive: neither failed nor ready — baker is in an unexpected state.
        _log.warning("sdf_splash: baker neither ready nor failed; skipping splash")
        return

    engine = SDFMorphEngine(
        text=text,
        hold_ms=hold_ms,
        morph_ms=morph_ms,
        mode=render_mode,
        font_size=_font,
        dissolve_spread=getattr(cfg, "sdf_dissolve_spread", 0.15),
        outline_w=getattr(cfg, "sdf_outline_width", 0.08),
        color=color,
    )
    engine._baker = baker  # inject pre-baked baker (ready already set)

    deadline = time.monotonic() + total_duration_s
    last = time.monotonic()
    try:
        # SKN4-3: hide-cursor write moved inside try so the finally always restores it.
        # il-osc-exempt: startup — splash runs before the Textual App is created; no driver available
        sys.stdout.write("\x1b[?25l\x1b[2J\x1b[H")
        sys.stdout.flush()
        while time.monotonic() < deadline:
            now = time.monotonic()
            dt_ms = (now - last) * 1000.0
            last = now
            frame = engine.tick(dt_ms, canvas_w=canvas_w, canvas_h=canvas_h)
            if frame:
                # il-osc-exempt: startup — splash runs before the Textual App is created; no driver available
                sys.stdout.write("\x1b[H" + frame)
                sys.stdout.flush()
            time.sleep(1 / 15)
    finally:
        # Restore cursor, clear screen
        # il-osc-exempt: startup — splash runs before the Textual App is created; no driver available
        sys.stdout.write("\x1b[?25h\x1b[2J\x1b[H")
        sys.stdout.flush()
