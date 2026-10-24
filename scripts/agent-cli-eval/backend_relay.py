#!/usr/bin/env python3
"""Relay agent requests to the model server and log each request and its token usage.

Every agent in the comparison reaches the server through this relay, so the logs
have the same form for all of them. Each POST adds one JSON line to --usage-log
with the prompt, completion and cached token counts the server reported, and the
seconds to the first response byte and to the end of the response. A count is
null when the response carries none. With --request-log, each POST also adds
one JSON line with the request body as the client sent it.

The relay also fixes one Codex incompatibility. Codex sends its base instructions
and its skills and permissions text as separate developer messages. llama.cpp
maps each one to a system message, and the Qwen chat template rejects any system
message after the first ("System message must be at the beginning."). For
Responses API requests, the relay joins the leading run of developer or system
messages into one. Everything else, streams included, passes unchanged.
"""

import argparse
import json
import logging
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_log = logging.getLogger("backend_relay")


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


def usage_counts(payload):
    """Return token counts from one chat-completions or Responses payload, or None."""
    if isinstance(payload.get("response"), dict):  # Responses stream event, for example response.completed
        payload = payload["response"]
    usage = payload.get("usage")
    if usage:
        details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
        return {"prompt_tokens": usage.get("prompt_tokens", usage.get("input_tokens")),
                "completion_tokens": usage.get("completion_tokens", usage.get("output_tokens")),
                "cached_tokens": details.get("cached_tokens")}
    timings = payload.get("timings")
    if timings:
        # llama.cpp streams send timings but no usage when the client does not set
        # stream_options.include_usage. prompt_n excludes the tokens read from the cache.
        return {"prompt_tokens": timings.get("prompt_n", 0) + timings.get("cache_n", 0),
                "completion_tokens": timings.get("predicted_n"), "cached_tokens": timings.get("cache_n")}
    return None


def _counts_from_line(line):
    line = line.strip()
    if not line.startswith(b"data:") or (b'"usage"' not in line and b'"timings"' not in line):
        return None
    try:
        return usage_counts(json.loads(line[5:]))
    except json.JSONDecodeError:
        _log.warning("cannot read usage from stream line", exc_info=True)
        return None


class Handler(BaseHTTPRequestHandler):
    backend = ""
    timeout = 600.0
    usage_log = None
    request_log = None
    log_lock = threading.Lock()

    def log_message(self, fmt, *args):
        _log.info("%s %s", self.address_string(), fmt % args)

    def _append(self, log, record):
        record = {"time": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                  "path": self.path, **record}
        with self.log_lock:
            log.write(json.dumps(record, ensure_ascii=False) + "\n")
            log.flush()

    def _forward(self):
        start = time.monotonic()
        data = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        if data and self.command == "POST" and self.request_log:
            self._append(self.request_log, {"body": json.loads(data)})
        if data and self.path.split("?", 1)[0].endswith("/responses"):
            data = json.dumps(merge_leading_developer(json.loads(data))).encode()
        headers = {k: v for k, v in self.headers.items() if k.lower() in ("content-type", "accept", "authorization")}
        # The Cloudflare proxy in front of Runpod pods answers 403 to the default "Python-urllib/3.x" user agent.
        headers["User-Agent"] = "agent-cli-eval-relay"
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
            stream = "text/event-stream" in resp.headers.get("Content-Type", "")
            pending, counts, first_byte = b"", None, None
            while chunk := resp.read1(65536):
                first_byte = first_byte or time.monotonic()
                self.wfile.write(chunk)
                self.wfile.flush()
                pending += chunk
                if stream:
                    *lines, pending = pending.split(b"\n")
                    for line in lines:
                        counts = _counts_from_line(line) or counts
        if not stream and pending:
            try:
                counts = usage_counts(json.loads(pending))
            except (json.JSONDecodeError, AttributeError):
                _log.warning("cannot read usage from response to %s", self.path, exc_info=True)
        if self.command == "POST":
            end = time.monotonic()
            self._append(self.usage_log, {"status": resp.status, **(
                counts or {"prompt_tokens": None, "completion_tokens": None, "cached_tokens": None}),
                "first_byte_s": round((first_byte or end) - start, 3), "seconds": round(end - start, 3)})

    do_GET = do_POST = _forward


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backend", required=True, help="server root of the OpenAI-style URL, for example http://127.0.0.1:8080")
    parser.add_argument("--usage-log", required=True, help="JSON Lines file that receives one record per POST")
    parser.add_argument("--request-log", help="JSON Lines file that receives the body of each POST")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--timeout", type=float, default=600.0, help="backend request timeout in seconds")
    args = parser.parse_args()
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%dT%H:%M:%SZ")
    Handler.backend, Handler.timeout = args.backend.rstrip("/"), args.timeout
    Handler.usage_log = open(args.usage_log, "a", encoding="utf-8")
    if args.request_log:
        Handler.request_log = open(args.request_log, "a", encoding="utf-8")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
