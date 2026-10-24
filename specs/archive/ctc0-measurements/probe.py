#!/usr/bin/env python3
"""CTC-0 probe: identify llama.cpp build + response shape on the target pod.

Target: https://5i3zgnnhengfn9-8080.proxy.runpod.net/v1  (model qwen3.8-27b)
Runs a tiny baseline request and dumps all response headers + body shape.
"""
import json, os, sys, time, urllib.request, urllib.error

BASE = "https://5i3zgnnhengfn9-8080.proxy.runpod.net/v1"
KEY = os.environ["RUNPOD_LLM_API_KEY"]

body = {
    "model": "qwen3.8-27b",
    "messages": [
        {"role": "user", "content": "Say ok."},
    ],
    "max_tokens": 8,
    "stream": False,
    "temperature": 0.7,
    "top_p": 0.95,
    "seed": 42,
}

req = urllib.request.Request(
    BASE + "/chat/completions",
    data=json.dumps(body).encode(),
    headers={
        "Authorization": f"Bearer {KEY}",
        "Content-Type": "application/json",
    },
    method="POST",
)
t0 = time.time()
try:
    with urllib.request.urlopen(req, timeout=120) as r:
        status = r.status
        headers = {k.lower(): v for k, v in r.headers.items()}
        raw = r.read().decode()
        elapsed = time.time() - t0
except urllib.error.HTTPError as e:
    status = e.code
    headers = {k.lower(): v for k, v in e.headers.items()}
    raw = e.read().decode()
    elapsed = time.time() - t0

print("=== HEADERS ===")
for k, v in sorted(headers.items()):
    if k.lower().startswith("authorization"):
        v = v[:6] + "..."
    print(f"{k}: {v}")
print(f"=== status={status} elapsed={elapsed:.2f}s ===")
try:
    d = json.loads(raw)
    print("=== body top-level keys ===", list(d))
    print("=== usage ===", json.dumps(d.get("usage")))
    ch = d.get("choices", [{}])[0]
    msg = ch.get("message", {})
    print("=== finish_reason ===", ch.get("finish_reason"))
    print("=== message keys ===", list(msg.keys()))
    for k in ("reasoning_content", "reasoning"):
        if k in msg:
            v = msg[k]
            print(f"=== {k} (first 300 chars, {len(v) if isinstance(v, str) else '?'} code points) ===")
            print(str(v)[:300])
    content = msg.get("content") or ""
    print("=== content (first 300 chars, %d code points) ===" % len(content))
    print(content[:300])
except Exception as e:
    print("=== raw body (first 800) ===", raw[:800])
    raise
