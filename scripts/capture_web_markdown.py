"""Open the WR-M1 synthetic completion fixture for terminal acceptance."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.capture_web_renderers import CaptureApp
from tests.tui.test_web_markdown import STRUCTURE, raw_result


class MarkdownCaptureApp(CaptureApp):
    def _complete_fixture(self):
        self.panel.focus()
        source = STRUCTURE + '\n\n[relative](/rel) [control](https://example.com/%1Bx)'
        data = json.loads(raw_result(self.tool_name, source))
        entries = data['data']['web'] if self.tool_name == 'web_search' else data['results']
        controls = 'CONTROL_SENTINEL \x1b]8;;https://evil.example\x07 INJECTED \x1b]8;;\x07 \x1b[31m'
        entries.append(dict(title='Control evidence', url='https://example.com/controls',
                            description=controls, content=controls))
        self.complete(json.dumps(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tool', choices=('web_search', 'web_extract'), default='web_search')
    args = parser.parse_args()
    MarkdownCaptureApp(args.tool, ROOT / 'hermes_cli/skins/hermes/DESIGN.md').run()


if __name__ == '__main__':
    main()
