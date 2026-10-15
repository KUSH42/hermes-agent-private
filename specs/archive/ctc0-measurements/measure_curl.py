#!/usr/bin/env python3
"""CTC-0 measurement runner (curl transport; RunPod CF proxy 403s HTTP/1.1 POSTs).

Same settings/cases as measure.py. Uses curl subprocess for transport.
"""
import json, os, subprocess, sys, time, datetime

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
    body_path = os.path.join(OUTDIR, f"body-{name}.json")
    with open(body_path, "w") as f:
        json.dump(body, f)
    row = {
        "case": name,
        "request_additions": additions,
        "utc_time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    t0 = time.time()
    try:
        proc = subprocess.run(
            ["curl", "-s", "--max-time", "600", "-w", "\n%{http_code}",
             BASE,
             "-H", f"Authorization: Bearer {KEY}",
             "-H", "Content-Type: application/json",
             "-d", f"@{body_path}"],
            capture_output=True, text=True, timeout=660,
        )
        out = proc.stdout
        nl = out.rfind("\n")
        raw, status = out[:nl], out[nl+1:].strip()
    except Exception as e:
        raw, status = json.dumps({"transport_error": f"{type(e).__name__}: {e}"}), "0"
    row["http_status"] = int(status) if status.isdigit() else status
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
        r = report[-1]
        print(f"  -> status={r.get('http_status')} "
              f"pt={r.get('prompt_tokens')} "
              f"ct={r.get('completion_tokens')} "
              f"reasoning_cp={r.get('reasoning_code_points')} "
              f"finish={r.get('finish_reason')}", file=sys.stderr, flush=True)
    out = os.path.join(OUTDIR, "ctc0-report.json")
    with open(out, "w") as f:
        json.dump(report, f, indent=1)
    print(f"\nReport written to {out}\n")
    for row in report:
        print(f"{row['case']:14s} status={row.get('http_status')} "
              f"finish={row.get('finish_reason')} "
              f"prompt={row.get('prompt_tokens')} completion={row.get('completion_tokens')} "
              f"reasoning_cp={row.get('reasoning_code_points')} "
              f"rc_present={row.get('reasoning_content_present')} "
              f"content_cp={row.get('content_code_points')}")

if __name__ == "__main__":
    main()
