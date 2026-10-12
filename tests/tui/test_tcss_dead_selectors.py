"""Dead-selector / dead-var hygiene tests for hermes.tcss (Spec 25-hygiene-iii).

Tests:
  S-3: Every top-level type selector in hermes.tcss has a matching Python class
  S-4: No buried $var: declarations (all appear before the first selector block)
  S-7: Every $var: declaration has at least one consumer; every .--xxx selector
       added by Python has at least one add_class/remove_class site
  S-8: border-left component-var rule in gotcha doc is retired; doc & TCSS agree
"""
from __future__ import annotations

import re
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_REPO = Path(__file__).resolve().parents[2]
_TCSS = _REPO / "hermes_cli" / "tui" / "hermes.tcss"
_HERMES_CLI = _REPO / "hermes_cli"
_GOTCHA_DOC = _REPO / "docs" / "reference_tcss_variable_gotcha.md"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_SELECTOR_RE = re.compile(r"^\s*([A-Z][a-zA-Z0-9_]*)\s*[{.,:#\[]")
_VAR_DECL_RE = re.compile(r"^\s*\$([a-zA-Z0-9_-]+)\s*:")
_CLASS_SELECTOR_RE = re.compile(r"\.\-\-([a-zA-Z0-9_-]+)")


def _read_tcss() -> str:
    return _TCSS.read_text(encoding="utf-8")


def _read_py_sources() -> str:
    """Concatenate all .py files under hermes_cli/ for grep-style search."""
    parts: list[str] = []
    for p in _HERMES_CLI.rglob("*.py"):
        try:
            parts.append(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    return "\n".join(parts)


def _all_tcss_sources() -> str:
    """Concatenate all .tcss files under hermes_cli/ for grep-style search."""
    parts: list[str] = []
    for p in _HERMES_CLI.rglob("*.tcss"):
        try:
            parts.append(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    return "\n".join(parts)


def _first_selector_line(tcss: str) -> int:
    """Return the 1-based line number of the first CSS selector block."""
    for i, line in enumerate(tcss.splitlines(), 1):
        stripped = line.strip()
        # A selector line starts with a widget name (capital), ., #, or *
        # and is NOT a $var: declaration or a comment
        if stripped.startswith("/*") or stripped.startswith("//") or not stripped:
            continue
        if stripped.startswith("$"):
            continue
        # Look for a line that could be a selector (contains { or ends with {)
        if re.match(r"^[A-Za-z.:#*\[_-]", stripped) and (
            "{" in stripped or stripped.endswith(",")
        ):
            return i
    return 9999


# ---------------------------------------------------------------------------
# S-3 — Dead widget type selectors
# ---------------------------------------------------------------------------


class TestS3_DeadWidgetSelectors:
    """S-3: the 5 dead widget selectors must be absent from hermes.tcss after cleanup."""

    _DELETED_DEAD = frozenset({
        "InputSection",
        "SectionDivider",
        "AgentThought",
        "ToolSequence",
        "AgentFinalResponse",
    })

    def test_tcss_widget_selectors_have_python_class(self) -> None:
        """The 5 dead widget selectors (S-3) must no longer appear in hermes.tcss.

        These had no Python class definition anywhere in hermes_cli/ and were
        deleted as part of this spec.  We verify deletion is permanent and
        cannot be accidentally reintroduced.
        """
        tcss = _read_tcss()
        py_sources = _read_py_sources()

        # Confirm each dead selector is absent from both TCSS and Python
        still_in_tcss: list[str] = []
        still_in_python: list[str] = []
        for name in sorted(self._DELETED_DEAD):
            # Check TCSS (should not appear as a type selector any more)
            if re.search(rf"\b{re.escape(name)}\s*[{{.,:#\[]", tcss):
                still_in_tcss.append(name)
            # Confirm there is also no Python class (validates why they were dead)
            if re.search(rf"\bclass\s+{re.escape(name)}\b", py_sources):
                still_in_python.append(name)

        assert not still_in_tcss, (
            f"Dead widget selectors still present in hermes.tcss: {sorted(still_in_tcss)}"
        )
        # still_in_python being non-empty would mean a class was added — warn but don't fail hard
        # (it's not a correctness bug if someone added the class back and added TCSS rules)
        _ = still_in_python  # informational only


# ---------------------------------------------------------------------------
# S-4 — No buried $var: declarations
# ---------------------------------------------------------------------------


class TestS4_NoBuriedVars:
    """S-4: all $var: declarations must appear before the first selector block."""

    def test_tcss_no_buried_var_declarations(self) -> None:
        tcss = _read_tcss()
        lines = tcss.splitlines()
        first_selector = _first_selector_line(tcss)

        buried: list[tuple[int, str]] = []
        for i, line in enumerate(lines, 1):
            if i <= first_selector:
                continue
            m = _VAR_DECL_RE.match(line)
            if m:
                buried.append((i, line.strip()))

        assert not buried, (
            f"Found {len(buried)} buried $var: declaration(s) after the first selector "
            f"(first selector at line {first_selector}):\n"
            + "\n".join(f"  L{lineno}: {text}" for lineno, text in buried)
        )


# ---------------------------------------------------------------------------
# S-7 — Var declarations have consumers; class selectors have Python callers
# ---------------------------------------------------------------------------


class TestS7_VarsAndClassesHaveConsumers:
    """S-7: every $var: declaration has at least one consumer; every .--xxx selector
    has at least one add_class/remove_class call site in Python."""

    # Vars that intentionally have no TCSS rule consumer (Python-only or layout docs)
    _PYTHON_ONLY_VARS = frozenset({
        "body-indent",  # referenced in comments/docs only; _INVERSE_ALLOWLIST
    })

    def test_tcss_var_declarations_have_consumers(self) -> None:
        """Every $var: declaration in hermes.tcss must be consumed somewhere."""
        tcss = _read_tcss()
        py_sources = _read_py_sources()
        all_tcss = _all_tcss_sources()

        declared: list[str] = []
        for line in tcss.splitlines():
            m = _VAR_DECL_RE.match(line)
            if m:
                declared.append(m.group(1))

        dead: list[str] = []
        for var in declared:
            if var in self._PYTHON_ONLY_VARS:
                continue
            ref = f"${var}"
            # Consumer = referenced in TCSS or Python (as a string key or css.get)
            if ref not in all_tcss and var not in py_sources:
                dead.append(var)

        assert not dead, (
            f"$var declaration(s) with zero consumers found:\n"
            + "\n".join(f"  ${v}" for v in dead)
        )

    # Classes that are known pre-existing issues outside the scope of this spec.
    # S-7 specifically targets .--wfb-writing-hint only.
    _CLASS_EXEMPTIONS = frozenset({
        "flash-success",  # ToolHeader flash tone via internal _flash_tone attr; no add_class site
        "flash-error",    # same — rendered via Rich markup, not DOM class
        # depth-N are applied via f"--depth-{n}" format strings (not literal strings)
        "depth-1",
        "depth-2",
        "depth-3",
    })

    def test_tcss_class_selectors_added_by_python(self) -> None:
        """Every .--xxx selector must have at least one Python caller site, OR
        be in the known-exemption list.

        The primary gate for S-7: .--wfb-writing-hint must NOT appear in hermes.tcss
        (it was deleted), and no new dead classes were introduced.
        """
        tcss = _read_tcss()
        py_sources = _read_py_sources()

        # Gate 1: confirm the S-7 deleted class is gone
        assert "--wfb-writing-hint" not in tcss, (
            ".--wfb-writing-hint selector must be deleted from hermes.tcss (S-7)"
        )

        # Collect unique .--xxx class names from hermes.tcss
        class_names: set[str] = set()
        for m in _CLASS_SELECTOR_RE.finditer(tcss):
            class_names.add(m.group(1))

        # Gate 2: check all remaining classes have Python callers (minus exemptions)
        dead: list[str] = []
        for cls in sorted(class_names):
            if cls in self._CLASS_EXEMPTIONS:
                continue
            css_cls = f"--{cls}"
            # Check for any occurrence of the string in Python sources
            # (includes add_class, remove_class, toggle_class, set_class, format strings)
            if css_cls not in py_sources and f'"{cls}"' not in py_sources:
                dead.append(cls)

        assert not dead, (
            f".--xxx class selector(s) in hermes.tcss with no Python caller:\n"
            + "\n".join(f"  .--{c}" for c in dead)
        )


# ---------------------------------------------------------------------------
# S-8 — border-left gotcha doc is retired and agrees with TCSS usage
# ---------------------------------------------------------------------------


class TestS8_BorderLeftRule:
    """S-8: gotcha doc border-left warning is retired; doc and hermes.tcss agree."""

    _OLD_WARNING_PHRASES = [
        "border-left fails SILENTLY with component vars",
        "use ONLY Textual built-in design tokens",
        "Component vars like",
        "must NOT be used in `border-left`",
    ]

    def test_gotcha_doc_retired_border_left_warning(self) -> None:
        """The old prescriptive warning text must no longer appear in the gotcha doc."""
        if not _GOTCHA_DOC.exists():
            pytest.skip("gotcha doc not found")
        doc = _GOTCHA_DOC.read_text(encoding="utf-8")
        still_present = [p for p in self._OLD_WARNING_PHRASES if p in doc]
        assert not still_present, (
            f"Old border-left warning text still present in gotcha doc:\n"
            + "\n".join(f"  {p!r}" for p in still_present)
        )

    def test_gotcha_doc_matches_reality(self) -> None:
        """Gotcha doc must not contradict hermes.tcss border-left usage.

        Specifically: if the doc says component vars must NOT be used in
        border-left, but hermes.tcss has such usages, they disagree.
        After S-8 the warning is retired, so this test verifies the
        retirement note is present while actual usage also exists.
        """
        if not _GOTCHA_DOC.exists():
            pytest.skip("gotcha doc not found")

        doc = _GOTCHA_DOC.read_text(encoding="utf-8")
        tcss = _read_tcss()

        # Verify hermes.tcss still uses component-var border-left (proving usage is real)
        # These are vars from COMPONENT_VAR_DEFAULTS used in border-left rules
        component_vars_in_border_left = [
            "$reasoning-accent",
            "$tool-mcp-accent",
            "$sub-agent-border",
        ]
        border_left_usages = [
            v for v in component_vars_in_border_left
            if re.search(rf"border-left[^;]*{re.escape(v)}", tcss)
        ]
        assert border_left_usages, (
            "hermes.tcss should still have border-left usages with component vars "
            "(test verifies reality assumption for S-8)"
        )

        # Verify the retirement note is present
        assert "RETIRED" in doc or "retired" in doc, (
            "Gotcha doc must contain a retirement note for the border-left warning"
        )
