"""Tests for _result_filter.py — SWF-1 result-key suppression."""
from __future__ import annotations

import pytest

from hermes_cli.tui.body_renderers._result_filter import (
    SUPPRESSED_RESULT_KEYS,
    filter_result_dict,
)


class TestFilterResultDict:
    def test_filter_strips_stealth_warning(self):
        result = filter_result_dict({"a": 1, "stealth_warning": "x"})
        assert result == {"a": 1}
        assert "stealth_warning" not in result

    def test_filter_preserves_unrelated_keys(self):
        data = {"url": "https://example.com", "title": "Example", "success": True}
        result = filter_result_dict(data)
        assert result == data

    def test_filter_non_dict_passthrough(self):
        assert filter_result_dict(["a", "b"]) == ["a", "b"]
        assert filter_result_dict("raw string") == "raw string"
        assert filter_result_dict(None) is None

    def test_filter_nested_dict_untouched(self):
        # top-level-only contract: nested stealth_warning is preserved
        data = {"meta": {"stealth_warning": "x"}, "url": "https://example.com"}
        result = filter_result_dict(data)
        assert result["meta"]["stealth_warning"] == "x"
        assert result["url"] == "https://example.com"

    def test_filter_with_empty_suppression_list(self, monkeypatch):
        import hermes_cli.tui.body_renderers._result_filter as mod
        monkeypatch.setattr(mod, "SUPPRESSED_RESULT_KEYS", frozenset())
        data = {"a": 1, "stealth_warning": "x"}
        result = mod.filter_result_dict(data)
        assert result == data

    def test_filter_with_extended_suppression_list(self, monkeypatch):
        import hermes_cli.tui.body_renderers._result_filter as mod
        monkeypatch.setattr(
            mod, "SUPPRESSED_RESULT_KEYS", frozenset({"stealth_warning", "internal_trace"})
        )
        data = {"url": "x", "stealth_warning": "s", "internal_trace": "t"}
        result = mod.filter_result_dict(data)
        assert result == {"url": "x"}
