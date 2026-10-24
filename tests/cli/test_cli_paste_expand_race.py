"""Paste placeholder expansion must survive a file deleted before the read.

A TOCTOU race (exists() then read) dropped the whole user message (#17666).
"""
from __future__ import annotations

from cli import HermesCLI


def _ref(path) -> str:
    return f"[Pasted text #1: 3 lines → {path}]"


def test_expands_existing_paste_file(tmp_path):
    f = tmp_path / "paste_1.txt"
    f.write_text("a\nb\nc", encoding="utf-8")
    out = HermesCLI._expand_paste_references(None, _ref(f))
    assert out == "a\nb\nc"


def test_missing_paste_file_keeps_placeholder(tmp_path):
    """A vanished file must keep the placeholder instead of raising and losing the input."""
    text = "see " + _ref(tmp_path / "gone.txt")
    assert HermesCLI._expand_paste_references(None, text) == text


def test_read_error_after_exists_keeps_placeholder(tmp_path, monkeypatch):
    """Race: exists() would be True but read raises OSError; the message must survive."""
    from pathlib import Path
    f = tmp_path / "paste_2.txt"
    f.write_text("x", encoding="utf-8")

    def boom(self, *a, **k):
        raise FileNotFoundError("deleted mid-read")

    monkeypatch.setattr(Path, "read_text", boom)
    text = _ref(f)
    assert HermesCLI._expand_paste_references(None, text) == text
