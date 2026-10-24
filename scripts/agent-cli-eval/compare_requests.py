#!/usr/bin/env python3
"""Compare the first main request each agent sent to the model server.

Reads <agent>.requests.jsonl and <agent>.usage.jsonl from one smoke.sh result
directory. The main request is the first request that carries tools; helper
requests without tools are skipped. Its server prompt tokens come from the usage
record on the same line number, which matches while the agent sends one request
at a time. Prints Markdown tables to stdout: prompt parts and their sizes,
request settings, and tool names. Writes the parts of each first request to
<dir>/compare/<agent>.{system.txt,tools.json,user.txt} for reading.

With --tokenize, sizes are exact token counts from the llama.cpp /tokenize
endpoint at EVAL_BASE_URL (EVAL_API_KEY is sent when set). The count for the
tools is the count of their JSON text; the chat template adds its own tokens,
which appear in the "other" column. Without --tokenize, sizes are characters.
"""

import argparse
import json
import os
import pathlib
import urllib.request

_BULK_KEYS = {"messages", "input", "tools", "instructions"}


def _text(content):
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content or [] if isinstance(part, dict))


def split_request(body):
    """Return (api, system text, tools, first user text, settings) for one chat or Responses body."""
    api = "responses" if "input" in body or "instructions" in body else "chat"
    items = body.get("messages") if api == "chat" else body.get("input")
    if isinstance(items, str):
        items = [{"role": "user", "content": items}]
    items = items or []
    system = [body["instructions"]] if body.get("instructions") else []
    rest = 0
    while rest < len(items) and items[rest].get("role") in ("system", "developer"):
        system.append(_text(items[rest].get("content")))
        rest += 1
    user = next((_text(i.get("content")) for i in items[rest:] if i.get("role") == "user"), "")
    tools = body.get("tools") or []
    settings = {k: v for k, v in body.items() if k not in _BULK_KEYS}
    return api, "\n\n".join(system), tools, user, settings


def tool_name(tool):
    return (tool.get("function") or {}).get("name") or tool.get("name") or tool.get("type", "?")


class Sizer:
    def __init__(self, tokenize):
        self.unit = "tokens" if tokenize else "chars"
        self.root = os.environ.get("EVAL_BASE_URL", "").rstrip("/").removesuffix("/v1") if tokenize else ""
        self.headers = {"Content-Type": "application/json", "User-Agent": "agent-cli-eval-compare"}
        if os.environ.get("EVAL_API_KEY"):
            self.headers["Authorization"] = f"Bearer {os.environ['EVAL_API_KEY']}"

    def __call__(self, text):
        if not self.root:
            return len(text)
        req = urllib.request.Request(f"{self.root}/tokenize", json.dumps({"content": text}).encode(), self.headers)
        with urllib.request.urlopen(req, timeout=120) as resp:
            return len(json.load(resp)["tokens"])


def _lines(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def _short(value):
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 60 else text[:57] + "..."


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dir", type=pathlib.Path, help="smoke.sh result directory")
    parser.add_argument("--tokenize", action="store_true", help="count tokens with the server at EVAL_BASE_URL")
    args = parser.parse_args()
    if args.tokenize and not os.environ.get("EVAL_BASE_URL"):
        parser.error("--tokenize needs EVAL_BASE_URL")
    size = Sizer(args.tokenize)
    out = args.dir / "compare"
    out.mkdir(exist_ok=True)

    rows = {}
    for log in sorted(args.dir.glob("*.requests.jsonl")):
        agent = log.name.removesuffix(".requests.jsonl")
        bodies = [record["body"] for record in _lines(log)]
        if not bodies:
            print(f"{agent}: no requests logged; skipped\n")
            continue
        main_index = next((i for i, body in enumerate(bodies) if body.get("tools")), 0)
        api, system, tools, user, settings = split_request(bodies[main_index])
        (out / f"{agent}.system.txt").write_text(system, encoding="utf-8")
        (out / f"{agent}.tools.json").write_text(json.dumps(tools, indent=2, ensure_ascii=False), encoding="utf-8")
        (out / f"{agent}.user.txt").write_text(user, encoding="utf-8")
        usage = args.dir / f"{agent}.usage.jsonl"
        records = _lines(usage) if usage.exists() else []
        prompt = records[main_index].get("prompt_tokens") if main_index < len(records) else None
        rows[agent] = {"api": api, "requests": len(bodies), "main": main_index + 1, "prompt": prompt, "system": size(system),
                       "tools": len(tools), "tools_size": size(json.dumps(tools, ensure_ascii=False)),
                       "user": size(user), "settings": settings, "names": [tool_name(t) for t in tools]}

    print(f"## First main request ({size.unit})\n")
    print("| Agent | API | Requests | Main request | Server prompt tokens | System | Tools | Tool JSON | First user message | Other |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for agent, r in rows.items():
        other = r["prompt"] - r["system"] - r["tools_size"] - r["user"] if r["prompt"] and args.tokenize else ""
        print(f"| {agent} | {r['api']} | {r['requests']} | {r['main']} | {r['prompt']} | {r['system']} | {r['tools']} | {r['tools_size']} | {r['user']} | {other} |")

    keys = sorted({k for r in rows.values() for k in r["settings"]})
    print("\n## Request settings (first main request)\n")
    print("| Setting | " + " | ".join(rows) + " |")
    print("| --- |" + " --- |" * len(rows))
    for key in keys:
        print(f"| {key} | " + " | ".join(_short(r["settings"][key]) if key in r["settings"] else "" for r in rows.values()) + " |")

    print("\n## Tools\n")
    for agent, r in rows.items():
        print(f"- {agent} ({len(r['names'])}): {', '.join(r['names'])}")
    print(f"\nParts written to {out}")


if __name__ == "__main__":
    main()
