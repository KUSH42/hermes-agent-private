"""Deterministic fake OpenAI-compatible server for the STE-T8 terminal matrix.

Usage: live_terminal_server.py PORT SECONDS[,SECONDS...]
Each streamed request emits a reasoning phase, then the corpus until its SECONDS pass
or the client disconnects. The list gives one value per streamed request; the last
value repeats. No model provider is used.
"""
import json
import random
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, LIMITS = int(sys.argv[1]), [float(v) for v in sys.argv[2].split(",")]
REQUESTS = [0]
LOG = sys.argv[3] if len(sys.argv) > 3 else None


def log(message):
    if LOG:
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


def segments():
    rng = random.Random(SEED)
    i = 0
    while True:
        kind = i % 9
        i += 1
        if kind == 0:
            yield [line(80)]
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
        seconds = LIMITS[min(REQUESTS[0], len(LIMITS) - 1)]
        REQUESTS[0] += 1
        log(f"stream request {REQUESTS[0]} limit {seconds}")

        def send(delta, finish=None):
            chunk = {"id": "x", "object": "chat.completion.chunk", "model": "fake-model",
                     "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
            self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
            self.wfile.flush()

        try:
            send({"role": "assistant", "content": ""})
            started = time.monotonic()
            for word in ("Checking the synthetic corpus before answering. " * 6).split(" "):
                send({"reasoning_content": word + " "})
                time.sleep(0.05)
            for segment in segments():
                for token in segment:
                    if time.monotonic() - started > seconds:
                        raise StopIteration
                    send({"content": token})
                    time.sleep(0.004 if len(token) == 1 else 0.03)
                time.sleep(0.05)
        except StopIteration:
            log("limit reached; sending stop")
            send({}, "stop")
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            # The client aborted the turn; the matrix scripts that on purpose.
            log("client disconnected")
        self.close_connection = True


ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
