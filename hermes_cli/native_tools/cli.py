"""Read-only native status command."""

import json
import sys

from .registry import Context, Registry


def status_command(args):
    from hermes_cli.config import load_config

    registry = Registry(settings=load_config().get("native_tools", {}))
    for error in registry.setting_errors:
        print(error, file=sys.stderr)
    for row in registry.status(Context.host()):
        print(json.dumps(row, sort_keys=True))
    raise SystemExit(2 if registry.setting_errors else 0)
