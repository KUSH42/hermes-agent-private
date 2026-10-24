#!/usr/bin/env python3
"""Translate Gemini API requests from Gemini CLI to an OpenAI chat-completions backend.

Gemini CLI speaks only the Google GenAI protocol. This proxy lets the agent CLI
comparison run Gemini CLI against the same llama.cpp server as the other agents.
It uses only the standard library, so it adds no supply-chain surface.

Every request goes to the backend model named by --model, whatever model the
client puts in the URL; Gemini CLI also calls fixed utility models.
"""

import argparse
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_log = logging.getLogger("gemini_openai_proxy")

_ROUTE = re.compile(r"^/v1(?:beta|alpha)?/models/[^:/]+:(generateContent|streamGenerateContent|countTokens)$")
_FINISH = {"stop": "STOP", "length": "MAX_TOKENS", "tool_calls": "STOP", "content_filter": "SAFETY"}


def _lower_types(schema):
    """Convert an OpenAPI-style Gemini schema (type "OBJECT") to JSON Schema (type "object")."""
    if isinstance(schema, dict):
        return {k: (v.lower() if k == "type" and isinstance(v, str) else _lower_types(v)) for k, v in schema.items()}
    if isinstance(schema, list):
        return [_lower_types(v) for v in schema]
    return schema


def _parts_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        content = content.get("parts", [])
    return "".join(p.get("text", "") for p in content if not p.get("thought"))


def _tool_output(response):
    if isinstance(response, dict) and set(response) == {"output"} and isinstance(response["output"], str):
        return response["output"]
    return json.dumps(response, ensure_ascii=False)


def to_openai(body, model):
    """Map a Gemini generateContent body to an OpenAI chat-completions body."""
    messages = []
    if body.get("systemInstruction"):
        messages.append({"role": "system", "content": _parts_text(body["systemInstruction"])})
    pending_ids = {}  # name -> call ids without a response, for responses that carry no id
    serial = 0
    for content in body.get("contents", []):
        parts = content.get("parts", [])
        if content.get("role") == "model":
            text, calls = "", []
            for p in parts:
                if "functionCall" in p:
                    fc = p["functionCall"]
                    serial += 1
                    call_id = fc.get("id") or f"call_{serial}"
                    pending_ids.setdefault(fc["name"], []).append(call_id)
                    calls.append({"id": call_id, "type": "function", "function": {
                        "name": fc["name"], "arguments": json.dumps(fc.get("args", {}), ensure_ascii=False)}})
                elif not p.get("thought"):
                    text += p.get("text", "")
            msg = {"role": "assistant", "content": text or None}
            if calls:
                msg["tool_calls"] = calls
            messages.append(msg)
            continue
        user_parts = []
        for p in parts:
            if "functionResponse" in p:
                fr = p["functionResponse"]
                queue = pending_ids.get(fr["name"], [])
                call_id = fr.get("id") or (queue[0] if queue else f"call_{fr['name']}")
                if call_id in queue:
                    queue.remove(call_id)
                messages.append({"role": "tool", "tool_call_id": call_id, "content": _tool_output(fr.get("response", {}))})
            elif "inlineData" in p and p["inlineData"].get("mimeType", "").startswith("image/"):
                data = p["inlineData"]
                user_parts.append({"type": "image_url", "image_url": {"url": f"data:{data['mimeType']};base64,{data['data']}"}})
            elif "text" in p and not p.get("thought"):
                user_parts.append({"type": "text", "text": p["text"]})
            elif not p.get("thought"):
                _log.warning("dropped unsupported user part with keys %s", sorted(p))
        if user_parts:
            if all(u["type"] == "text" for u in user_parts):
                messages.append({"role": "user", "content": "".join(u["text"] for u in user_parts)})
            else:
                messages.append({"role": "user", "content": user_parts})

    out = {"model": model, "messages": messages}
    tools = []
    for group in body.get("tools", []):
        for decl in group.get("functionDeclarations", []):
            params = decl.get("parametersJsonSchema") or _lower_types(decl.get("parameters")) or {"type": "object", "properties": {}}
            tools.append({"type": "function", "function": {"name": decl["name"], "description": decl.get("description", ""), "parameters": params}})
    if tools:
        out["tools"] = tools
        mode = body.get("toolConfig", {}).get("functionCallingConfig", {}).get("mode")
        if mode in ("ANY", "NONE"):
            out["tool_choice"] = {"ANY": "required", "NONE": "none"}[mode]

    cfg = body.get("generationConfig", {})
    for src, dst in (("temperature", "temperature"), ("topP", "top_p"), ("topK", "top_k"),
                     ("maxOutputTokens", "max_tokens"), ("stopSequences", "stop")):
        if src in cfg:
            out[dst] = cfg[src]
    schema = cfg.get("responseJsonSchema") or _lower_types(cfg.get("responseSchema"))
    if schema:
        out["response_format"] = {"type": "json_schema", "json_schema": {"name": "response", "schema": schema}}
    elif cfg.get("responseMimeType") == "application/json":
        out["response_format"] = {"type": "json_object"}
    if cfg.get("thinkingConfig", {}).get("thinkingBudget") == 0:
        out["chat_template_kwargs"] = {"enable_thinking": False}
    return out


def _call_parts(calls):
    parts = []
    for call in calls:
        raw = call["function"].get("arguments") or "{}"
        try:
            args = json.loads(raw)
        except json.JSONDecodeError:
            _log.warning("tool call %s has invalid JSON arguments; passing raw text", call["function"].get("name"), exc_info=True)
            args = {"_raw_arguments": raw}
        parts.append({"functionCall": {"id": call.get("id") or "", "name": call["function"]["name"], "args": args}})
    return parts


def _usage(usage):
    if not usage:
        return None
    meta = {"promptTokenCount": usage.get("prompt_tokens", 0), "candidatesTokenCount": usage.get("completion_tokens", 0),
            "totalTokenCount": usage.get("total_tokens", 0)}
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached:
        meta["cachedContentTokenCount"] = cached
    return meta


def _chunk(parts=None, finish=None, usage=None, model=""):
    cand = {"index": 0}
    if parts:
        cand["content"] = {"role": "model", "parts": parts}
    if finish:
        cand["finishReason"] = _FINISH.get(finish, "OTHER")
    out = {"candidates": [cand], "modelVersion": model}
    if usage:
        out["usageMetadata"] = usage
    return out


def from_openai(resp, model):
    """Map a non-streaming OpenAI chat completion to a Gemini response."""
    choice = resp["choices"][0]
    msg = choice.get("message", {})
    parts = []
    if msg.get("reasoning_content"):
        parts.append({"text": msg["reasoning_content"], "thought": True})
    if msg.get("content"):
        parts.append({"text": msg["content"]})
    parts += _call_parts(msg.get("tool_calls") or [])
    return _chunk(parts, choice.get("finish_reason") or "stop", _usage(resp.get("usage")), model)


class Handler(BaseHTTPRequestHandler):
    backend = ""
    model = ""
    api_key = ""
    timeout = 600.0

    def log_message(self, fmt, *args):
        _log.info("%s %s", self.address_string(), fmt % args)

    def _send_json(self, status, obj):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _error(self, status, message):
        self._send_json(status, {"error": {"code": status, "message": message, "status": "UNAVAILABLE" if status >= 500 else "INVALID_ARGUMENT"}})

    def _backend(self, payload):
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(f"{self.backend}/chat/completions", json.dumps(payload).encode(), headers)
        return urllib.request.urlopen(req, timeout=self.timeout)

    def do_POST(self):
        match = _ROUTE.match(self.path.split("?", 1)[0])
        if not match:
            _log.warning("unsupported path %s", self.path)
            self._error(404, f"gemini_openai_proxy does not support {self.path}")
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        method = match.group(1)
        if method == "countTokens":
            # Estimate only: about 4 characters per token. Gemini CLI uses the count for display and compression hints.
            contents = body.get("contents") or body.get("generateContentRequest", {}).get("contents", [])
            self._send_json(200, {"totalTokens": len(json.dumps(contents)) // 4})
            return
        payload = to_openai(body, self.model)
        try:
            if method == "generateContent":
                with self._backend(payload) as resp:
                    self._send_json(200, from_openai(json.load(resp), self.model))
            else:
                payload["stream"] = True
                payload["stream_options"] = {"include_usage": True}
                with self._backend(payload) as resp:
                    self._stream(resp)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            _log.error("backend returned HTTP %s: %s", exc.code, detail[:2000])
            self._error(exc.code, detail)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            _log.exception("backend request failed")
            self._error(503, f"backend request failed: {exc}")

    def _stream(self, resp):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def emit(obj):
            self.wfile.write(b"data: " + json.dumps(obj, ensure_ascii=False).encode() + b"\r\n\r\n")
            self.wfile.flush()

        calls, finish, usage = {}, None, None
        for raw in resp:
            line = raw.decode().strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            event = json.loads(data)
            usage = event.get("usage") or usage
            for choice in event.get("choices", []):
                delta = choice.get("delta", {})
                if delta.get("reasoning_content"):
                    emit(_chunk([{"text": delta["reasoning_content"], "thought": True}], model=self.model))
                if delta.get("content"):
                    emit(_chunk([{"text": delta["content"]}], model=self.model))
                for tc in delta.get("tool_calls") or []:
                    slot = calls.setdefault(tc.get("index", 0), {"id": "", "function": {"name": "", "arguments": ""}})
                    slot["id"] = tc.get("id") or slot["id"]
                    fn = tc.get("function") or {}
                    slot["function"]["name"] += fn.get("name") or ""
                    slot["function"]["arguments"] += fn.get("arguments") or ""
                finish = choice.get("finish_reason") or finish
        emit(_chunk(_call_parts(calls[i] for i in sorted(calls)), finish or "stop", _usage(usage), self.model))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backend", required=True, help="OpenAI-style base URL, for example http://127.0.0.1:8080/v1")
    parser.add_argument("--model", required=True, help="backend model name for every request")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--timeout", type=float, default=600.0, help="backend request timeout in seconds")
    args = parser.parse_args()
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%dT%H:%M:%SZ")
    # The key comes from the environment so that it does not appear in the process list.
    Handler.backend, Handler.model, Handler.timeout = args.backend.rstrip("/"), args.model, args.timeout
    Handler.api_key = os.environ.get("EVAL_API_KEY", "")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
