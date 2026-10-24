#!/usr/bin/env python3
"""Join the leading developer messages of Codex Responses requests into one message.

Codex sends its base instructions and its skills and permissions text as separate
developer messages. llama.cpp maps each one to a system message, and the Qwen
chat template rejects any system message after the first ("System message must
be at the beginning."). This proxy joins the leading run of developer or system
messages into one and forwards everything else, streams included, unchanged.
"""

import argparse
import json
import logging
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_log = logging.getLogger("codex_responses_proxy")


def _text(content):
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content)


def merge_leading_developer(body):
    items = body.get("input")
    if not isinstance(items, list):
        return body
    count = 0
    while count < len(items) and items[count].get("type", "message") == "message" and items[count].get("role") in ("developer", "system"):
        count += 1
    if count > 1:
        merged = {"type": "message", "role": "developer", "content": [
            {"type": "input_text", "text": "\n\n".join(_text(item.get("content", "")) for item in items[:count])}]}
        body["input"] = [merged] + items[count:]
    return body


class Handler(BaseHTTPRequestHandler):
    backend = ""
    timeout = 600.0

    def log_message(self, fmt, *args):
        _log.info("%s %s", self.address_string(), fmt % args)

    def _forward(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        if data and self.path.split("?", 1)[0].endswith("/responses"):
            data = json.dumps(merge_leading_developer(json.loads(data))).encode()
        headers = {k: v for k, v in self.headers.items() if k.lower() in ("content-type", "accept", "authorization")}
        req = urllib.request.Request(self.backend + self.path, data or None, headers, method=self.command)
        try:
            resp = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            resp = exc
            _log.warning("backend returned HTTP %s for %s", exc.code, self.path)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            _log.exception("backend request failed")
            self.send_error(503, f"backend request failed: {exc}")
            return
        with resp:
            self.send_response(resp.status)
            self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
            self.end_headers()
            while chunk := resp.read1(65536):
                self.wfile.write(chunk)
                self.wfile.flush()

    do_GET = do_POST = _forward


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backend", required=True, help="server root of the OpenAI-style URL, for example http://127.0.0.1:8080")
    parser.add_argument("--port", type=int, default=8789)
    parser.add_argument("--timeout", type=float, default=600.0, help="backend request timeout in seconds")
    args = parser.parse_args()
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%dT%H:%M:%SZ")
    Handler.backend, Handler.timeout = args.backend.rstrip("/"), args.timeout
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
