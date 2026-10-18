"""Native status and explicit installation commands."""

import json
import sys

from .registry import Context, Registry


def install_command(args):
    from .install import Installer
    from .pins import ManifestError

    try:
        installer = Installer()
        requested = installer.requested(args.tool)
    except (ManifestError, ValueError, OSError):
        # Invalid input is reported without exposing local paths or file content.
        print("Invalid native install arguments or manifest", file=sys.stderr)
        raise SystemExit(2) from None
    results = []
    try:
        for tool in requested:
            result = installer.install(tool)
            results.append(result)
            print(json.dumps(result, sort_keys=True), flush=True)
    except KeyboardInterrupt:
        # The transaction context cleans staging before the batch stops.
        print(json.dumps({"ok": False, "reason": "interrupted"}), flush=True)
        raise SystemExit(130) from None
    ok = all(result["ok"] for result in results)
    print(json.dumps({"ok": ok, "attempted": len(results)}, sort_keys=True), flush=True)
    raise SystemExit(0 if ok else 1)


def status_command(args):
    from hermes_cli.config import load_config

    registry = Registry(settings=load_config().get("native_tools", {}))
    for error in registry.setting_errors:
        print(error, file=sys.stderr)
    for row in registry.status(Context.host()):
        print(json.dumps(row, sort_keys=True))
    raise SystemExit(2 if registry.setting_errors else 0)
