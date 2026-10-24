"""Content classifier — full Phase C heuristics."""
from __future__ import annotations

from hermes_cli.tui.web_result_model import WEB_TOOL_NAMES
from hermes_cli.tui.file_result_model import SEARCH_FILES_TOOL, interpret_search_files_result

import hashlib
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from functools import lru_cache

# M-ST-9: thread-local used to propagate cancel_event into _classify_uncached without
# changing the _cached_classify / classify_content signature (cache key stability).
_classify_thread_local = threading.local()

from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
from hermes_cli.tui.ansi import strip_ansi

_log = logging.getLogger(__name__)

_CLASSIFY_MAX_BYTES: int = 65536

_LOG_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}"
    r"|\b(INFO|WARN(?:ING)?|ERROR|DEBUG|TRACE|FATAL)\b)"
)

_CODE_EXTS = (".py", ".js", ".ts", ".tsx", ".rs", ".go", ".java", ".c", ".cpp",
              ".h", ".rb", ".php", ".swift", ".kt", ".scala", ".sh", ".bash",
              ".zsh", ".json", ".yaml", ".yml", ".toml", ".sql", ".html", ".css", ".md")

# MC-5: named confidence thresholds — single source of truth for body_renderers dispatch.
THRESHOLDS: dict[str, float] = {
    "KIND_MIN_CONFIDENCE":       0.5,  # <= this → fall to FallbackRenderer (existing: strict >)
    "KIND_DISCLOSURE_BAND_LOW":  0.5,  # band is conf > 0.5 and conf < 0.7 (strict bounds)
    "KIND_DISCLOSURE_BAND_HIGH": 0.7,
    "KIND_HIGH_CONFIDENCE":      0.8,  # above this → strict-rule overrides relaxed
}


def _is_table(lines: list[str]) -> bool:
    delim = "|" if sum(1 for l in lines if "|" in l) > sum(1 for l in lines if "\t" in l) else "\t"
    cols = [len(l.split(delim)) for l in lines if l.strip()]
    if not cols:
        return False
    modal = max(set(cols), key=cols.count)
    if modal < (3 if delim == "|" else 2):
        return False
    return sum(1 for c in cols if c == modal) / len(cols) >= 0.85


# PRF2-3 / STR3-4: manual LRU with MD5 hash key. Maxsize 16 × 64 KiB ≈ 1 MiB cap.
_classify_cache: OrderedDict[tuple[str, str, str | None], ClassificationResult] = OrderedDict()
_CLASSIFY_CACHE_MAXSIZE = 16
# M-ST-7: lock guards LRU bookkeeping and counter increments; held only for O(1) dict ops
# (not around _classify_uncached which can take up to 50ms).
_classify_cache_lock = threading.Lock()


def _cached_classify(output_raw: str, tool_name: str, arg_query: str | None) -> ClassificationResult:
    global _classify_cache_hits, _classify_cache_misses
    _hash = hashlib.md5(output_raw.encode(), usedforsecurity=False).hexdigest()
    _key = (_hash, tool_name, arg_query)
    with _classify_cache_lock:
        if _key in _classify_cache:
            _classify_cache.move_to_end(_key)  # STR3-4: LRU promotion on hit
            _classify_cache_hits += 1
            return _classify_cache[_key]
        _classify_cache_misses += 1
    # _classify_uncached runs outside the lock — can take up to 50ms
    result = _classify_uncached(output_raw, tool_name, arg_query)
    with _classify_cache_lock:
        if len(_classify_cache) >= _CLASSIFY_CACHE_MAXSIZE:
            _classify_cache.popitem(last=False)  # evict least-recently-used
        _classify_cache[_key] = result
    return result


def _classify_uncached(output_raw: str, tool_name: str, arg_query: str | None) -> ClassificationResult:
    # STR-7/STR2-20: callers already truncate to _CLASSIFY_MAX_BYTES before calling this
    # function (see classify_content at line 166). The inner slice is redundant.
    text = output_raw
    if not text.strip():
        return ClassificationResult(ResultKind.EMPTY, 1.0)

    _deadline = time.monotonic() + 0.050

    # Binary check: ASCII control chars (< 0x20) excluding tab/newline/CR/ESC
    sample = text[:4096].encode("utf-8", errors="replace")
    nonprint = sum(1 for b in sample if b < 0x20 and b not in (0x09, 0x0A, 0x0D, 0x1B))
    if nonprint / max(1, min(4096, len(sample))) > 0.05:
        # L-TB-8: route non-printable payloads to BINARY kind (BinaryRenderer).
        return ClassificationResult(ResultKind.BINARY, 0.95)

    # Diff: unified diff markers at line start
    if re.search(r"^(---|\+\+\+|@@)", strip_ansi(text), re.MULTILINE):
        return ClassificationResult(ResultKind.DIFF, 0.9)

    # Deadline check before heavy regex (M-ST-9: also check cancel_event)
    _cancel_ev = getattr(_classify_thread_local, "cancel_event", None)
    if time.monotonic() > _deadline or (_cancel_ev is not None and _cancel_ev.is_set()):
        _log.warning("classify_content: 50ms budget exceeded for %d-byte payload", len(text))
        return ClassificationResult(ResultKind.TEXT, 0.0)

    # Search: ≥ 3 lines with line-number prefix
    hits = len(re.findall(r"^\s*\d+[:\-]\s", text, re.MULTILINE))
    if hits >= 3:
        return ClassificationResult(
            ResultKind.SEARCH, 0.85,
            {"hit_count": hits, "query": arg_query}
        )

    # Deadline check before JSON parse (M-ST-9: also check cancel_event)
    if time.monotonic() > _deadline or (_cancel_ev is not None and _cancel_ev.is_set()):
        _log.warning("classify_content: 50ms budget exceeded for %d-byte payload", len(text))
        return ClassificationResult(ResultKind.TEXT, 0.0)

    # JSON: only if starts with { or [ and has some content
    s = text.lstrip()
    if s and s[0] in "{[" and (len(text) > 20 or "\n" in text):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                # rg-style search: {matches:[{path,line,content}], ...}
                matches = parsed.get("matches")
                if isinstance(matches, list) and matches and isinstance(matches[0], dict) \
                        and ("path" in matches[0] or "file" in matches[0]):
                    return ClassificationResult(
                        ResultKind.SEARCH, 0.9,
                        {"hit_count": len(matches), "query": arg_query, "json": True},
                    )
                # Web/news search: {"data": {"web": [...]} or {"news": [...]}}
                data_inner = parsed.get("data")
                if isinstance(data_inner, dict):
                    web = data_inner.get("web")
                    if isinstance(web, list) and web and isinstance(web[0], dict):
                        return ClassificationResult(
                            ResultKind.SEARCH, 0.9,
                            {"hit_count": len(web), "query": arg_query, "json": True, "source": "web"},
                        )
                    news = data_inner.get("news")
                    if isinstance(news, list) and news and isinstance(news[0], dict):
                        return ClassificationResult(
                            ResultKind.SEARCH, 0.9,
                            {"hit_count": len(news), "query": arg_query, "json": True, "source": "news"},
                        )
                # Extraction results: {"results": [{url, title, content}]}
                results = parsed.get("results")
                if isinstance(results, list) and results and isinstance(results[0], dict):
                    first = results[0]
                    if any(k in first for k in ("url", "title", "content")):
                        return ClassificationResult(
                            ResultKind.SEARCH, 0.9,
                            {"hit_count": len(results), "query": arg_query, "json": True, "source": "extract"},
                        )
            return ClassificationResult(ResultKind.JSON, 0.95)
        except json.JSONDecodeError:  # il-ex-1-exempt: malformed JSON is expected from partial/streaming content; safe to skip
            pass

    # Deadline check before table check (M-ST-9: also check cancel_event)
    if time.monotonic() > _deadline or (_cancel_ev is not None and _cancel_ev.is_set()):
        _log.warning("classify_content: 50ms budget exceeded for %d-byte payload", len(text))
        return ClassificationResult(ResultKind.TEXT, 0.0)

    # Table: consistent column structure
    lines = [l for l in text.splitlines() if l.strip() and not l.startswith("#")]
    if len(lines) >= 3 and _is_table(lines):
        return ClassificationResult(ResultKind.TABLE, 0.8)

    # Log: level tokens or timestamps
    log_hits = sum(1 for ln in text.splitlines()[:20] if _LOG_RE.search(ln))
    if log_hits >= 2:
        return ClassificationResult(ResultKind.LOG, 0.7)

    # Code: fenced block or file extension match
    if text.startswith("```") or (tool_name and any(
        (arg_query or "").endswith(ext) for ext in _CODE_EXTS
    )):
        return ClassificationResult(ResultKind.CODE, 0.75)

    return ClassificationResult(ResultKind.TEXT, 1.0)


def classify_content(payload: object) -> ClassificationResult:
    """Classify tool output. Returns ClassificationResult."""
    output_raw = getattr(payload, "output_raw", None) or ""
    tool_name = getattr(payload, "tool_name", None) or ""
    args = getattr(payload, "args", None) or {}
    # Extract query from common arg keys
    query = None
    if args:
        for key in ("query", "pattern", "regex", "search"):
            val = args.get(key)
            if val:
                query = str(val)
                break
        # Also check path for code extension detection
        if not query:
            query = str(args.get("path", "")) or None
    # Exact web tools use the complete envelope, outside the prefix cache.
    if tool_name in WEB_TOOL_NAMES:
        from hermes_cli.tui.web_result_model import interpret_web_result
        model = interpret_web_result(tool_name, output_raw)
        if model is None:
            return ClassificationResult(ResultKind.TEXT, 1.0)
        if tool_name == "web_search":
            return ClassificationResult(ResultKind.SEARCH, 1.0, {
                "hit_count": model.result_count, "query": query, "json": True, "source": "web",
            })
        return ClassificationResult(ResultKind.TEXT, 1.0, {
            "page_count": model.result_count, "page_error_count": model.page_error_count,
        })
    if tool_name == SEARCH_FILES_TOOL:
        file_model = interpret_search_files_result(output_raw)
        if file_model is not None:
            return ClassificationResult(ResultKind.SEARCH, 1.0, {
                "hit_count": file_model.row_count, "query": query, "json": True, "mode": file_model.mode,
            })
    # STR-7: truncate before passing to cached function; prevents large string cache pinning
    from hermes_cli.tui.perf import measure

    label = "content_classify_worker_ms" if output_raw.count("\n") > 200 else "content_classify_ms"
    with measure(label, budget_ms=30.0 if label.endswith("worker_ms") else 3.0, silent=True):
        return _cached_classify(output_raw[:_CLASSIFY_MAX_BYTES], tool_name, query)


# Expose cache_clear + cache_info for tests (mirrors lru_cache interface).
# Manual LRU stays — _classify_cache keys on md5(output_raw) to keep up to 64 KiB
# strings out of the dict; @lru_cache would key on the raw string and 64× memory.
from functools import _CacheInfo  # type: ignore[attr-defined]
_classify_cache_hits = 0
_classify_cache_misses = 0


def _cache_clear() -> None:
    global _classify_cache_hits, _classify_cache_misses
    _classify_cache.clear()
    _classify_cache_hits = 0
    _classify_cache_misses = 0


def _cache_info() -> _CacheInfo:
    return _CacheInfo(
        hits=_classify_cache_hits,
        misses=_classify_cache_misses,
        maxsize=_CLASSIFY_CACHE_MAXSIZE,
        currsize=len(_classify_cache),
    )


classify_content.cache_clear = _cache_clear  # type: ignore[attr-defined]
_cached_classify.cache_clear = _cache_clear  # type: ignore[attr-defined]
_cached_classify.cache_info = _cache_info  # type: ignore[attr-defined]
