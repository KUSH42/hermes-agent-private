#!/usr/bin/env python3
"""CTC-0 measurement: template/effort support on the pinned qwen3.8-27b pod.

Target:   https://5i3zgnnhengfn9-8080.proxy.runpod.net/v1/chat/completions
Model:    qwen3.8-27b (GGUF Q6_K, 27320697856 params)
Date:     2026-10-10 (UTC, per-run timestamps recorded in report)

Fixed settings (identical for every case):
  messages:  [ {role: user, content: PROMPT} ]   (no system message)
  PROMPT:    "What is 27 * 43? Show your work step by step, then give the
              final answer on the last line."
  seed:      42
  temperature: 0.7
  top_p:     0.95
  max_tokens: 1024
  stream:    false

Per-case request additions (exact):
  baseline : none
  disabled : chat_template_kwargs: {enable_thinking: false}   (top-level body field)
  enabled  : chat_template_kwargs: {enable_thinking: true}    (top-level body field)
  low      : reasoning_effort: "low"      (top-level body field)
  medium   : reasoning_effort: "medium"   (top-level body field)
  high     : reasoning_effort: "high"     (top-level body field)
  -- diagnostic probes (evidence only, not in the spec case table): --
  diag_xhigh : reasoning_effort: "xhigh"  (template default value per chat_template.jinja)
  diag_bogus : reasoning_effort: "bogus"  (invalid value; tests template raise path)

Measurement unit:
  usage.completion_tokens_details.reasoning_tokens if present (it is NOT on
  this server); otherwise Unicode code points of message.reasoning_content.
  Distinguishes missing reasoning_content vs present-but-empty.

Output: JSON report to stdout; raw responses saved to raw-<case>.json.
"""
import json, os, sys, time, urllib.request, urllib.error, datetime

BASE = "https://5i3zgnnhengfn9-8080.proxy.runpod.net/v1/chat/completions"
KEY = os.environ["RUNPOD_LLM_API_KEY"]
OUTDIR = os.path.dirname(os.path.abspath(__file__))

PROMPT = ("What is 27 * 43? Show your work step by step, then give the "
          "final answer on the last line.")

def base_body():
    return {
        "model": "qwen3.8-27b",
        "messages": [{"role": "user", "content": PROMPT}],
        "seed": 42,
        "temperature": 0.7,
        "top_p": 0.95,
        "max_tokens": 1024,
        "stream": False,
    }

CASES = [
    ("baseline", {}),
    ("disabled", {"chat_template_kwargs": {"enable_thinking": False}}),
    ("enabled",  {"chat_template_kwargs": {"enable_thinking": True}}),
    ("low",      {"reasoning_effort": "low"}),
    ("medium",   {"reasoning_effort": "medium"}),
    ("high",     {"reasoning_effort": "high"}),
    ("diag_xhigh", {"reasoning_effort": "xhigh"}),
    ("diag_bogus", {"reasoning_effort": "bogus"}),
]

def run_case(name, additions):
    body = base_body()
    body.update(additions)
    req = urllib.request.Request(
        BASE,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {KEY}",
                 "Content-Type": "application/json"},
        method="POST",
    )
    row = {
        "case": name,
        "request_additions": additions,
        "utc_time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            row["http_status"] = r.status
            raw = r.read().decode()
    except urllib.error.HTTPError as e:
        row["http_status"] = e.code
        raw = e.read().decode()
    except Exception as e:
        row["http_status"] = None
        raw = json.dumps({"transport_error": f"{type(e).__name__}: {e}"})
    row["elapsed_s"] = round(time.time() - t0, 2)
    try:
        d = json.loads(raw)
    except Exception:
        row["parse_error"] = True
        row["raw_first_400"] = raw[:400]
        return row
    ch = (d.get("choices") or [{}])[0]
    msg = ch.get("message", {})
    usage = d.get("usage", {}) or {}
    rc = msg.get("reasoning_content")
    row["finish_reason"] = ch.get("finish_reason")
    row["prompt_tokens"] = usage.get("prompt_tokens")
    row["completion_tokens"] = usage.get("completion_tokens")
    row["has_reasoning_details"] = "completion_tokens_details" in usage
    row["reasoning_content_present"] = "reasoning_content" in msg
    row["reasoning_code_points"] = len(rc) if isinstance(rc, str) else None
    row["content_code_points"] = len(msg.get("content") or "") if isinstance(msg.get("content"), str) else None
    row["content_first_200"] = (msg.get("content") or "")[:200]
    row["reasoning_first_200"] = (rc or "")[:200]
    row["system_fingerprint"] = d.get("system_fingerprint")
    with open(os.path.join(OUTDIR, f"raw-{name}.json"), "w") as f:
        f.write(raw)
    return row

def main():
    report = []
    for name, additions in CASES:
        print(f"running case {name} ...", file=sys.stderr, flush=True)
        report.append(run_case(name, additions))
        print(f"  -> status={report[-1].get('http_status')} "
              f"pt={report[-1].get('prompt_tokens')} "
              f"ct={report[-1].get('completion_tokens')} "
              f"reasoning_cp={report[-1].get('reasoning_code_points')} "
              f"finish={report[-1].get('finish_reason')}", file=sys.stderr, flush=True)
    out = os.path.join(OUTDIR, "ctc0-report.json")
    with open(out, "w") as f:
        json.dump(report, f, indent=1)
    print(f"\nReport written to {out}\n")
    # compact summary
    for row in report:
        print(f"{row['case']:14s} status={row.get('http_status')} "
              f"finish={row.get('finish_reason')} "
              f"prompt={row.get('prompt_tokens')} completion={row.get('completion_tokens')} "
              f"reasoning_cp={row.get('reasoning_code_points')} "
              f"rc_present={row.get('reasoning_content_present')} "
              f"content_cp={row.get('content_code_points')}")

if __name__ == "__main__":
    main()
