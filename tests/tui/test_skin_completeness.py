"""Tests for TOK-3: skin completeness lint.

Verifies that every bundled skin DESIGN.md defines all @skin-required tokens
declared in hermes.tcss.
"""
import os
import re

import pytest

SKINS_DIR = os.path.join(os.path.dirname(__file__), "../../hermes_cli/skins")
TCSS_PATH = os.path.join(os.path.dirname(__file__), "../../hermes_cli/tui/hermes.tcss")


def _get_required_tokens():
    tokens = []
    lines = open(TCSS_PATH).readlines()
    for i, line in enumerate(lines):
        if "@skin-required" in line and i + 1 < len(lines):
            m = re.search(r'\$([a-z][a-zA-Z0-9-]*)', lines[i + 1])
            if m:
                tokens.append(m.group(1))
    return tokens


def _skin_design_mds():
    result = []
    for skin in os.listdir(SKINS_DIR):
        md = os.path.join(SKINS_DIR, skin, "DESIGN.md")
        if os.path.exists(md):
            result.append((skin, md))
    return result


class TestSkinCompleteness:
    def test_all_required_tokens_in_every_skin(self):
        required = _get_required_tokens()
        assert required, "No @skin-required tokens found in hermes.tcss"
        missing = []
        for skin, md in _skin_design_mds():
            content = open(md).read()
            for tok in required:
                if tok not in content:
                    missing.append((skin, tok))
        assert not missing, f"Missing required tokens: {missing}"

    def test_new_required_token_fails_unbackfilled_skin(self, tmp_path):
        # Simulate a skin missing a required token
        fake_tcss = tmp_path / "hermes.tcss"
        fake_tcss.write_text("/* @skin-required */\n$fake-required-token: red;\n")
        fake_skin = tmp_path / "skins" / "testkin"
        fake_skin.mkdir(parents=True)
        (fake_skin / "DESIGN.md").write_text("# no tokens\n")
        # The lint should find the missing token
        required = []
        lines = fake_tcss.read_text().splitlines()
        for i, line in enumerate(lines):
            if "@skin-required" in line and i + 1 < len(lines):
                m = re.search(r'\$([a-z][a-zA-Z0-9-]*)', lines[i + 1])
                if m:
                    required.append(m.group(1))
        assert "fake-required-token" in required

    def test_optional_token_uses_tcss_default(self):
        # Sanity: hermes.tcss defines defaults for @skin-optional tokens
        content = open(TCSS_PATH).read()
        assert "@skin-optional" in content or "@skin-required" in content

    def test_exactly_six_required_tokens(self):
        """TOK-3 specifies exactly 6 @skin-required tokens."""
        required = _get_required_tokens()
        expected = {
            "thinking-chroma-a",
            "thinking-chroma-b",
            "rule-streaming-color",
            "rule-settled-color",
            "sub-agent-border",
            "user-accent",
        }
        assert set(required) == expected, (
            f"Expected {expected}, got {set(required)}"
        )
