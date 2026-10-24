"""Test-only observation of panel identity and removal in the real terminal app."""

import json
import logging
import os
from pathlib import Path
import sys
import threading
import time

TRACE = os.environ.get("ORDER2_TRACE")


def install():
    try:
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            module = sys.modules.get("hermes_cli.tui.services.tools")
            service = getattr(module, "ToolRenderingService", None)
            ingress_module = sys.modules.get("hermes_cli.tui.services.stream_ingress")
            ingress_type = getattr(ingress_module, "StreamIngress", None)
            if service is not None and ingress_type is not None:
                break
            time.sleep(.05)
        else:
            raise RuntimeError("Tool rendering service did not load")
        lock = threading.Lock()
        retired = []
        generated = []

        def record(kind, **fields):
            with lock:
                with Path(TRACE).open("a") as stream:
                    stream.write(json.dumps({"kind": kind, **fields}) + "\n")

        original_open = service.open_tool_generation
        original_hold = ingress_module.StreamIngress._hold_generation_removal
        original_start = service.start_tool_call

        def opening(self, slot, name, **kwargs):
            attached = sum(bool((v.panel or v.block).is_attached) for v in retired)
            original_open(self, slot, name, **kwargs)
            view = self._tool_views_by_gen_index[slot]
            generated.append(view)
            record("generation", slot=slot, name=name, panel=id(view.panel),
                   retired_attached=attached)

        def hold(self, future):
            for view in generated:
                if (view.state == module.ToolCallState.GENERATED
                        and all(view is not old for old in retired)
                        and self.app._svc_tools._tool_views_by_gen_index.get(view.gen_index) is not view):
                    retired.append(view)
                    record("cancel", slot=view.gen_index, acknowledged=True)
            return original_hold(self, future)

        def start(self, call, name, args, gen_index=None, **kwargs):
            original_start(self, call, name, args, gen_index, **kwargs)
            view = self._tool_views_by_id[call]
            record("start", call=call, slot=gen_index, panel=id(view.panel),
                   generated_left=len(self._tool_views_by_gen_index))

        service.open_tool_generation = opening
        ingress_module.StreamIngress._hold_generation_removal = hold
        service.start_tool_call = start
        record("probe_ready")
    except Exception:
        logging.getLogger(__name__).exception("Order-2 live probe failed")


if TRACE:
    threading.Thread(target=install, daemon=True).start()
