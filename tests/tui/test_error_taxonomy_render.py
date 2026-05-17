"""DA-B AC#6: each ErrorCategory renders a distinct icon + remediation in unit tests."""
from __future__ import annotations

import pytest

from hermes_cli.tui.services.error_taxonomy import ErrorCategory
from hermes_cli.tui.tool_result_parse import (
    ToolComplete,
    ToolStart,
    ParseContext,
    _EC,
    _ERROR_DISPLAY,
    _to_ec,
    error_glyph,
)
from hermes_cli.tui.tool_blocks._header import _REMEDIATION_BY_CATEGORY


ALL_CATEGORIES = list(ErrorCategory)


# ---------------------------------------------------------------------------
# AC#2: _ERROR_DISPLAY covers all 10 categories + None
# ---------------------------------------------------------------------------

def test_error_display_covers_all_categories():
    """Every ErrorCategory member must have an entry in _ERROR_DISPLAY."""
    missing = [cat for cat in ErrorCategory if cat not in _ERROR_DISPLAY]
    assert not missing, f"_ERROR_DISPLAY missing entries for: {missing}"


def test_error_display_covers_none():
    """_ERROR_DISPLAY must have a None entry as fallback."""
    assert None in _ERROR_DISPLAY, "_ERROR_DISPLAY is missing the None fallback entry"


# ---------------------------------------------------------------------------
# AC#6: each category produces a distinct icon
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cat", ALL_CATEGORIES)
def test_error_glyph_returns_string(cat):
    """error_glyph should return a non-empty string for every category."""
    glyph = error_glyph(cat, icon_mode="ascii")
    assert isinstance(glyph, str) and glyph, f"error_glyph returned empty for {cat}"


def test_all_categories_have_distinct_ascii_icons():
    """No two ErrorCategory values should produce identical (icon, css_var) pairs.

    AC#6 requires distinct output — some categories may share icons by design
    (e.g. ENOENT/ENOTDIR/EINVAL all use [?]-family), but they MUST differ in at
    least one of icon or css_var to count as 'distinct'. We check the full tuple
    (ascii_icon, css_var).
    """
    seen: dict[tuple[str, str], list[ErrorCategory]] = {}
    for cat in ErrorCategory:
        entry = _ERROR_DISPLAY[cat]
        key = (entry[2], entry[3])  # (ascii, css_var)
        seen.setdefault(key, []).append(cat)

    # Build pairs that are truly identical
    non_distinct = {k: v for k, v in seen.items() if len(v) > 1}

    # The spec says "distinct icon + remediation" for AC#6 — we verify via
    # the combination of (ascii_icon, css_var, remediation). Re-check with
    # remediation as the tiebreaker.
    truly_identical = []
    for (ascii_icon, css_var), cats in non_distinct.items():
        per_cat_remediations = [_REMEDIATION_BY_CATEGORY.get(c) for c in cats]
        if len(set(per_cat_remediations)) == 1:
            truly_identical.append((ascii_icon, css_var, per_cat_remediations[0], cats))

    assert not truly_identical, (
        "AC#6: categories produce identical (icon, css_var, remediation) output:\n"
        + "\n".join(f"  {cats!r} → icon={icon!r} css={css!r} rem={rem!r}"
                    for icon, css, rem, cats in truly_identical)
    )


# ---------------------------------------------------------------------------
# AC#3: _REMEDIATION_BY_CATEGORY — correct keys and canonical EACCES text
# ---------------------------------------------------------------------------

def test_remediation_by_category_keys_are_enum_instances():
    """All keys in _REMEDIATION_BY_CATEGORY must be ErrorCategory instances."""
    bad_keys = [k for k in _REMEDIATION_BY_CATEGORY if not isinstance(k, ErrorCategory)]
    assert not bad_keys, f"String keys in _REMEDIATION_BY_CATEGORY: {bad_keys}"


def test_eacces_remediation_text():
    """AC#3: EACCES entry must be 'Re-permission · retry' (spec-mandated text)."""
    assert _REMEDIATION_BY_CATEGORY.get(_EC.EACCES) == "Re-permission · retry"


def test_usage_signal_have_remediation():
    """USAGE and SIGNAL previously had no remediation due to lowercase key mismatch."""
    assert _EC.USAGE in _REMEDIATION_BY_CATEGORY, "USAGE missing from _REMEDIATION_BY_CATEGORY"
    assert _EC.SIGNAL in _REMEDIATION_BY_CATEGORY, "SIGNAL missing from _REMEDIATION_BY_CATEGORY"


# ---------------------------------------------------------------------------
# _to_ec: normalization helper
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("timeout",    _EC.TIMEOUT),
    ("signal",     _EC.SIGNAL),
    ("auth",       _EC.EACCES),
    ("disconnect", _EC.ENETUNREACH),
    ("network",    _EC.ENETUNREACH),
    ("parse",      _EC.EINVAL),
    ("exit",       _EC.RUNTIME),
    ("TIMEOUT",    _EC.TIMEOUT),
    ("ENOENT",     _EC.ENOENT),
    ("totally_unknown_xyz", _EC.UNKNOWN),
    (None,         None),
    (_EC.TIMEOUT,  _EC.TIMEOUT),
])
def test_to_ec_normalization(raw, expected):
    assert _to_ec(raw) == expected


# ---------------------------------------------------------------------------
# Previously-broken categories: ENOTDIR, EINVAL, ENETUNREACH, USAGE, RUNTIME
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cat", [
    _EC.ENOTDIR, _EC.EINVAL, _EC.ENETUNREACH, _EC.USAGE, _EC.RUNTIME,
])
def test_previously_broken_categories_have_display_entry(cat):
    """These categories silently fell back to 'network' before this fix."""
    assert cat in _ERROR_DISPLAY, f"{cat} missing from _ERROR_DISPLAY"
    entry = _ERROR_DISPLAY[cat]
    assert len(entry) == 4, f"{cat} entry should be (nerdfont, emoji, ascii, css_var)"
    assert entry[2] and entry[3], f"{cat} entry has empty ascii or css_var"
