"""Verify sparse Anthropic identities and response retirement in a 120x40 tmux terminal."""

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import shlex
import subprocess
import tempfile
import threading
import time

import yaml

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = Path(__file__).resolve().parent


def run_case(case):
    out = EVIDENCE / f"live-{case}"
    out.mkdir(exist_ok=True)
    for capture in out.glob("*.term"):
        capture.unlink()  # Replace only this harness's captures from its prior run.
    finished = threading.Event()
    requests = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            return  # The evidence records protocol events without request headers.

        def do_GET(self):
            self.respond({"data": [{"id": "claude-synthetic", "object": "model"}]})

        def respond(self, value):
            body = json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if not request.get("stream"):
                self.respond({"id": "synthetic", "type": "message", "role": "assistant",
                    "model": "claude-synthetic", "content": [{"type": "text", "text": "Synthetic title"}],
                    "stop_reason": "end_turn", "stop_sequence": None,
                    "usage": {"input_tokens": 1, "output_tokens": 1}})
                return
            requests.append({"path": self.path, "sequence": len(requests) + 1})
            number = len(requests)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()

            def send(kind, **fields):
                payload = {"type": kind, **fields}
                self.wfile.write((f"event: {kind}\ndata: {json.dumps(payload)}\n\n").encode())
                self.wfile.flush()

            def text(index, value):
                send("content_block_start", index=index, content_block={"type": "text", "text": ""})
                send("content_block_delta", index=index, delta={"type": "text_delta", "text": value})
                send("content_block_stop", index=index)
                time.sleep(.2)

            def tool(index, call, name):
                send("content_block_start", index=index,
                     content_block={"type": "tool_use", "id": call, "name": name, "input": {}})
                arguments = json.dumps({"command": f"printf SYNTHETIC_{call.upper()}"})
                for start in range(0, len(arguments), 12):
                    send("content_block_delta", index=index,
                         delta={"type": "input_json_delta", "partial_json": arguments[start:start + 12]})
                    time.sleep(.15)
                send("content_block_stop", index=index)

            send("message_start", message={"id": f"message-{number}", "type": "message", "role": "assistant",
                "model": "claude-synthetic", "content": [], "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 0}})
            if case == "pairing" and number == 1:
                text(0, "Synthetic paragraph A.\n\n")
                tool(1, "call-a", "terminal")
                text(2, "Synthetic paragraph B.\n\n")
                tool(3, "call-b", "terminal")
                reason = "tool_use"
            elif case == "retirement" and number == 1:
                tool(0, "rejected-a", "terminal")
                tool(1, "rejected-b", "frobnicate_widget")
                reason = "tool_use"
            elif case == "retirement" and number == 2:
                text(0, "Synthetic correction.\n\n")
                text(1, "Synthetic replacement.\n\n")
                tool(2, "survivor", "terminal")
                reason = "tool_use"
            else:
                text(0, "SYNTHETIC ORDER2 COMPLETE\n")
                reason = "end_turn"
            send("message_delta", delta={"stop_reason": reason, "stop_sequence": None}, usage={"output_tokens": 10})
            send("message_stop")
            if reason == "end_turn":
                finished.set()
            self.close_connection = True

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    name = f"order2-{case}-{os.getpid()}"

    def tmux(*args):
        return subprocess.run(["tmux", *args], check=True, capture_output=True, text=True).stdout

    try:
        with tempfile.TemporaryDirectory(prefix="hermes-order2-") as scratch:
            config = {"model": {"default": "claude-synthetic", "provider": "anthropic",
                "base_url": f"http://127.0.0.1:{server.server_port}", "context_length": 100000},
                "toolsets": ["terminal"], "display": {"skin": "default"},
                "terminal": {"backend": "local"}, "agent": {"max_iterations": 6}}
            (Path(scratch) / "config.yaml").write_text(yaml.safe_dump(config))
            trace = out / "projection.jsonl"
            trace.write_text("")
            command = shlex.join(["env", "TERM=xterm-256color", f"HERMES_HOME={scratch}",
                "ANTHROPIC_API_KEY=synthetic-local-key", "HERMES_REDUCED_MOTION=1", "HERMES_YOLO_MODE=1",
                f"ORDER2_TRACE={trace}", f"PYTHONPATH={EVIDENCE / 'live_probe'}:{ROOT}",
                str(ROOT / "venv/bin/hermes")])
            tmux("new-session", "-d", "-s", name, "-x", "120", "-y", "40", "-c", scratch, command)
            deadline = time.monotonic() + 35
            while time.monotonic() < deadline:
                pane = tmux("capture-pane", "-p", "-t", name)
                if "claude-synthetic" in pane and "probe_ready" in trace.read_text():
                    break
                time.sleep(.2)
            else:
                (out / "startup.term").write_text(pane)
                raise AssertionError("Live CLI did not become ready")
            (out / "startup.term").write_text(pane)
            time.sleep(.5)
            tmux("send-keys", "-t", name, "-l", "Run the synthetic order-2 fixture.")
            tmux("send-keys", "-t", name, "Enter")
            deadline = time.monotonic() + 40
            captures = 0
            previous = None
            while time.monotonic() < deadline:
                pane = tmux("capture-pane", "-p", "-t", name)
                if pane != previous:
                    (out / f"{captures:03d}.term").write_text(pane)
                    previous = pane
                    captures += 1
                if finished.is_set() and "SYNTHETIC ORDER2 COMPLETE" in pane:
                    break
                time.sleep(.2)
            time.sleep(.5)
            (out / "final.term").write_text(tmux("capture-pane", "-p", "-t", name))
            events = [json.loads(line) for line in trace.read_text().splitlines()]
            generations = [e for e in events if e["kind"] == "generation"]
            starts = [e for e in events if e["kind"] == "start"]
            if case == "pairing":
                passed = (finished.is_set() and [e["slot"] for e in generations] == [1, 3]
                          and [e["slot"] for e in starts] == [1, 3]
                          and all(s["panel"] == g["panel"] for s, g in zip(starts, generations)))
            else:
                passed = (finished.is_set() and [e["slot"] for e in generations] == [0, 1, 2]
                          and generations[-1]["retired_attached"] == 0
                          and len([e for e in events if e["kind"] == "cancel" and e["acknowledged"]]) == 2
                          and len(starts) == 1 and starts[0]["panel"] == generations[-1]["panel"])
            result = {"case": case, "passed": passed, "terminal": "xterm-256color", "size": "120x40",
                "os": platform.platform(), "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "requests": requests, "captures": captures, "stream_finished": finished.is_set()}
            (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
            print(json.dumps(result), flush=True)
            assert passed, f"{case} live acceptance failed; inspect {out}"
    finally:
        subprocess.run(["tmux", "kill-session", "-t", name], capture_output=True)
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    for case in ["pairing", "retirement"]:
        run_case(case)
