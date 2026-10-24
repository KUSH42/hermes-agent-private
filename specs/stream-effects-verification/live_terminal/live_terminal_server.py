"""Deterministic fake OpenAI-compatible server for the STE-T8 terminal matrix.

Usage: live_terminal_server.py PORT PLAN LOG CONTENT_DIR
PLAN is a JSON list with one object per streamed request; the last object repeats:
  {"seconds": S}             reasoning, then the corpus until S seconds pass or the client disconnects
  {"seconds": S, "tool": N}  the same, then one execute_code call that prints N synthetic lines
  {"segments": N}            reasoning, then exactly the first N corpus segments (fixed source text)
Each streamed request writes the content it sent to CONTENT_DIR/request-<n>.txt, and the log
records the monotonic send time of every source-to-display marker (`§<request>.<index>`).
No model provider is used.
"""
import hashlib
import json
import os
import random
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, PLAN, LOG, CONTENT_DIR = int(sys.argv[1]), json.loads(sys.argv[2]), sys.argv[3], sys.argv[4]
REQUESTS = [0]
# Synthetic tool output: one line every 20 ms, so the tool block streams while title motion runs.
TOOL_CODE = ("import time\nfor i in range({lines}):\n"
             "    print(f'synthetic tool line {{i:04d}} ' + 'x' * 48, flush=True)\n    time.sleep(0.02)\n")


def log(message):
    with open(LOG, "a") as handle:
            handle.write(f"{time.monotonic():.3f} {message}\n")
SEED = 20261016
PROSE = ("The synthetic stream moves through a long paragraph of ordinary prose so that "
         "word wrapping, cursor position, and settle timing all see realistic input. ")
CODE = "def synthetic(value):\n    return [item * 2 for item in range(value) if item % 3 == 0]\n"
CJK = "合成テキストの流れを確認する。漢字とかなが混在する行です。" * 3 + "\n"
COMBINING = "éàôüñ " * 12 + "\n"
EMOJI = "ok \U0001F600 \U0001F680 ❤️ \U0001F468‍\U0001F469‍\U0001F467 " * 6 + "\n"


def line(n):
    return (PROSE * (n // len(PROSE) + 1))[:n] + "\n"


def marker(request, index):
    """Source-to-display marker: unique per request and 80-character segment, never wrapped."""
    return f"§{request}.{index:03d} "


def segments(request):
    rng = random.Random(SEED)
    i = 0
    while True:
        kind = i % 9
        i += 1
        if kind == 0:
            tag = marker(request, i // 9)
            yield [tag + line(80 - len(tag))]
        elif kind == 1:
            yield [line(1024)]
        elif kind == 2:
            yield [line(8192)]
        elif kind == 3:
            yield list("one-character tokens arrive here\n")
        elif kind == 4:
            yield [PROSE] * rng.randint(8, 24)  # burst
        elif kind == 5:
            yield [CJK]
        elif kind == 6:
            yield [COMBINING]
        elif kind == 7:
            yield [EMOJI]
        else:
            yield [CODE]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _json(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._json({"object": "list", "data": [{"id": "fake-model", "object": "model"}]})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        request = json.loads(self.rfile.read(length) or b"{}")
        if not request.get("stream"):
            self._json({"id": "x", "object": "chat.completion", "model": "fake-model",
                        "choices": [{"index": 0, "finish_reason": "stop",
                                     "message": {"role": "assistant", "content": "Synthetic title"}}],
                        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        step = PLAN[min(REQUESTS[0], len(PLAN) - 1)]
        REQUESTS[0] += 1
        number = REQUESTS[0]
        log(f"stream request {number} plan {json.dumps(step, sort_keys=True)}")
        sent = []

        def send(delta, finish=None):
            chunk = {"id": "x", "object": "chat.completion.chunk", "model": "fake-model",
                     "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
            self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
            self.wfile.flush()
            sent.append(delta.get("content") or "")

        def finish(reason, message):
            log(message)
            send({}, reason)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        try:
            send({"role": "assistant", "content": ""})
            started = time.monotonic()
            for word in ("Checking the synthetic corpus before answering. " * 6).split(" "):
                send({"reasoning_content": word + " "})
                time.sleep(0.05)
            for count, segment in enumerate(segments(number)):
                if "segments" in step and count >= step["segments"]:
                    break
                for token in segment:
                    if "seconds" in step and time.monotonic() - started > step["seconds"]:
                        raise StopIteration
                    send({"content": token})
                    if token.startswith("§"):
                        log(f"marker {token.split()[0]} sent {time.monotonic():.6f}")
                    time.sleep(0.004 if len(token) == 1 else 0.03)
                time.sleep(0.05)
            finish("stop", f"segments complete after {time.monotonic() - started:.1f} s; sending stop")
        except StopIteration:
            if step.get("tool"):
                arguments = json.dumps({"code": TOOL_CODE.format(lines=int(step["tool"]))})
                send({"tool_calls": [{"index": 0, "id": f"call_synthetic_{number}", "type": "function",
                                      "function": {"name": "execute_code", "arguments": arguments}}]})
                finish("tool_calls", "limit reached; sending execute_code call")
            else:
                finish("stop", "limit reached; sending stop")
        except (BrokenPipeError, ConnectionResetError):
            # The client aborted the turn; the matrix scripts that on purpose.
            log("client disconnected")
        text = "".join(sent)
        with open(os.path.join(CONTENT_DIR, f"request-{number}.txt"), "w", encoding="utf-8") as handle:
            handle.write(text)
        log(f"request {number} content chars {len(text)} sha256 {hashlib.sha256(text.encode()).hexdigest()}")
        self.close_connection = True


ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
