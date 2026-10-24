"""DA-B AC#5 (standalone): AST gate — no string-constant keys in taxonomy dicts.

Mirrors test_invariants.py::test_error_taxonomy_closure so the gate can be
run independently without loading the full invariant suite.
"""
from __future__ import annotations

import ast
import pathlib

_OWNER_FILES = [
    "hermes_cli/tui/tool_result_parse.py",
    "hermes_cli/tui/tool_blocks/_header.py",
]
_PREFIXES = ("_ERROR_", "_REMEDIATION_", "_RECOVERY_")


def _collect_string_key_violations(repo_root: pathlib.Path) -> list[str]:
    violations = []
    for rel in _OWNER_FILES:
        path = repo_root / rel
        if not path.exists():
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                name = target.id if isinstance(target, ast.Name) else None
                if not name:
                    continue
                if not any(name.startswith(p) for p in _PREFIXES):
                    continue
                if not isinstance(node.value, ast.Dict):
                    continue
                for key in node.value.keys:
                    if isinstance(key, ast.Constant) and isinstance(key.value, str):
                        violations.append(
                            f"{rel}:{node.lineno}: {name} has string key {key.value!r}"
                        )
    return violations


def test_no_string_keys_in_taxonomy_dicts():
    """AC#5: every taxonomy dict in owner files uses ErrorCategory enum keys, not strings."""
    repo_root = pathlib.Path(__file__).parent.parent.parent
    violations = _collect_string_key_violations(repo_root)
    assert not violations, (
        "String-constant keys found in taxonomy dicts:\n" + "\n".join(violations)
    )


def test_gate_catches_string_keys(tmp_path):
    """Negative gate: the scanner must flag a synthetic file with string keys."""
    fake_root = tmp_path / "repo"
    target_dir = fake_root / "hermes_cli" / "tui"
    target_dir.mkdir(parents=True)
    fake_file = target_dir / "tool_result_parse.py"
    fake_file.write_text(
        '_ERROR_DISPLAY = {"timeout": ("a", "b", "c", "d")}\n',
        encoding="utf-8",
    )
    violations = _collect_string_key_violations(fake_root)
    assert violations, "negative gate: expected a violation but found none"
