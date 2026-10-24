"""Capture synthetic WR-L panels or open the same fixture in a terminal."""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from textual.binding import Binding
from hermes_cli.tui.skin_loader import load_skin_full
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.tool_panel.layout_resolver import LayoutDecision, _clamp_for_tier
from tests.tui.test_web_integration import WebApp, NAMES


def fixture(name, empty=False):
    if empty:
        return json.dumps({"data": {"web": [], "news": []}} if name == "web_search" else {"results": []})
    common = dict(title="[red]Literal title[/red]", url="https://example.com/guide?x=[bold]",
                  description="漢字 source snippet " * 30 + "SNIPPET_END",
                  content="# Returned heading\n\nParagraph.\n\n    code()\n" + "漢字 page line\n" * 35 + "CONTENT_END")
    unsafe = dict(title="Unsafe URL remains text", url="javascript:alert(1)",
                  description="OSC: \x1b]8;;https://evil.example\x07 INJECTED \x1b]8;;\x07 CSI: \x1b[31m RED")
    return json.dumps({"data": {"web": [common, unsafe, 7], "news": []}} if name == "web_search" else {
        "results": [common, dict(title="Failed page", url="https://example.com/failed", error="\x1b[31m PAGE_FAILED"),
                    dict(title="Policy page", blocked_by_policy=dict(host="example.com", rule="blocked", source="synthetic")),
                    unsafe, 7]}, ensure_ascii=False)


class CaptureApp(WebApp):
    CSS_PATH = ROOT / "hermes_cli/tui/hermes.tcss"
    BINDINGS = [Binding("q", "quit", "Quit", priority=True), Binding("h", "hero", "HERO", priority=True),
                Binding("d", "default", "DEFAULT", priority=True), Binding("e", "end", "Scroll end", priority=True),
                Binding("b", "begin", "Scroll start", priority=True)]

    def __init__(self, name, skin, empty=False):
        self.skin_vars, self.component_vars = load_skin_full(skin)
        self.empty_fixture = empty
        super().__init__(name)
        self.theming = self

    def copy_text_with_hint(self, text):
        """Send the complete body through Textual's terminal clipboard channel."""
        self.copy_to_clipboard(text)
        self.notify("Copy sent to terminal; check your clipboard.")

    def get_css_variables(self):
        return {**super().get_css_variables(), **getattr(self, "skin_vars", {}),
                **getattr(self, "component_vars", {})}

    async def on_mount(self):
        self.call_after_refresh(self._complete_fixture)

    def _complete_fixture(self):
        self.panel.focus()
        self.complete(fixture(self.tool_name, self.empty_fixture))

    def select_tier(self, tier):
        self.panel._user_override_tier = tier
        self.panel._apply_layout(LayoutDecision(
            tier=tier, footer_visible=tier not in (DensityTier.COMPACT, DensityTier.TRACE),
            width=max(1, self.size.width - 2), clamp_rows=_clamp_for_tier(tier), reason="user"))
        self.panel._body_pane.apply_density(tier)

    def action_hero(self):
        self.select_tier(DensityTier.HERO)

    def action_default(self):
        self.select_tier(DensityTier.DEFAULT)

    def action_end(self):
        self.query_one("VerticalScroll").scroll_end(animate=False)

    def action_begin(self):
        self.query_one("VerticalScroll").scroll_home(animate=False)


async def captures(output):
    output.mkdir(parents=True, exist_ok=True)
    records = []
    skins = {"hermes": ROOT / "hermes_cli/skins/hermes/DESIGN.md",
             "dracula": Path.home() / ".hermes/skins/dracula/DESIGN.md"}
    for skin, path in skins.items():
        for name in NAMES:
            for width, height in ((40, 20), (100, 35)):
                for empty in (False, True):
                    app = CaptureApp(name, path, empty)
                    async with app.run_test(size=(width, height)) as pilot:
                        await pilot.pause()
                        for tier in DensityTier:
                            app.select_tier(tier)
                            await pilot.pause()
                            case = "empty" if empty else "mixed"
                            filename = f"{name}-{skin}-{case}-{tier.value}-{width}x{height}.svg"
                            app.save_screenshot(filename, str(output))
                            records.append(dict(file=filename, tool=name, skin=skin, fixture=case,
                                                tier=tier.value, width=width, height=height,
                                                raw_retained=app.block._renderer_output_raw == fixture(name, empty)))
    (output / "manifest.json").write_text(json.dumps({
        "captured_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "driver": "Textual Pilot", "captures": records}, indent=2) + "\n")
    print(f"Captured {len(records)} panels; raw retained in {sum(r['raw_retained'] for r in records)} cases.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--tool", choices=NAMES, default="web_search")
    parser.add_argument("--skin", type=Path, default=ROOT / "hermes_cli/skins/hermes/DESIGN.md")
    args = parser.parse_args()
    if args.output:
        asyncio.run(captures(args.output))
    else:
        CaptureApp(args.tool, args.skin).run()


if __name__ == "__main__":
    main()
