"""The title spinner must write OSC 0 with one atomic os.write on fd 1.

The spinner thread runs beside prompt_toolkit's renderer (classic mode) and
Textual's writer thread (TUI mode). Writing through prompt_toolkit's output
buffer interleaves with those writers and splits the escape sequence, which
prints garbage into the transcript. The closure lives inside HermesCLI.run(),
so this is a source-structure gate.
"""

import ast
import inspect
import textwrap

import cli


def _set_terminal_title_source() -> str:
    tree = ast.parse(textwrap.dedent(inspect.getsource(cli.HermesCLI.run)))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_set_terminal_title":
            return ast.unparse(node)
    raise AssertionError("_set_terminal_title closure not found in HermesCLI.run")


def test_title_written_atomically_so_spinner_cannot_corrupt_render_stream():
    src = _set_terminal_title_source()
    assert "os.write(1" in src
    assert "write_raw" not in src, "prompt_toolkit buffer races with render threads"


def test_title_write_does_not_require_prompt_toolkit_app_so_tui_mode_gets_titles():
    # In Textual mode the prompt_toolkit app never runs; gating on self._app
    # would make the OS title spinner depend on an unrelated object.
    src = _set_terminal_title_source()
    assert "self._app" not in src
