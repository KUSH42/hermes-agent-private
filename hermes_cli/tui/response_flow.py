"""ResponseFlowEngine — per-turn streaming markdown processor for the TUI.  # il-glyph-exempt: pre-DSR literal

Receives complete lines from LiveLineWidget._commit_lines(); routes prose
through StreamingBlockBuffer + apply_inline_markdown/apply_block_line, and
mounts StreamingCodeBlock widgets for fenced code blocks.

Reuses the existing PT-mode pipeline from agent/rich_output.py without
modification.  New code is a thin integration layer.

Architecture
------------
- One ResponseFlowEngine per MessagePanel (per assistant turn).
- Created lazily in MessagePanel.on_mount() so panel.app is available.
- State machine: NORMAL ↔ IN_CODE (fence open/close detection).
- Multi-section prose: each fence open mounts a new CopyableBlock after the
  StreamingCodeBlock so post-code prose renders in DOM order below the block.

Kill switch
-----------
HERMES_MARKDOWN=0  →  MARKDOWN_ENABLED = False  →  engine not created in
on_mount()  →  raw text path used (no markdown processing).
MARKDOWN_ENABLED is read once at module import time; monkeypatch-safe because
MessagePanel.on_mount() imports it fresh each time it runs.

The /markdown [on|off] command is a different switch. It keeps the engine and
only skips block and inline styling per line (app._markdown_enabled, config
display.markdown). See ResponseFlowEngine._style_prose_line.
"""

from __future__ import annotations

import logging
import os
import re

import threading
import time as _time
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Literal, Optional

from rich.cells import cell_len
from rich.text import Text
from textual.widget import Widget
from textual.app import ComposeResult

from hermes_cli.tui.ansi import (
    _ANSI_RE,
    _NORM_ORPHAN_RE,
    _ORPHANED_CSI_RE,
    _STRIP_ORPHAN_RE,
    normalize_ansi_for_render,
    strip_ansi,
)
from hermes_cli.tui.env import is_truthy_env
from hermes_cli.tui.services._thread_utils import safe_call_from_thread

if TYPE_CHECKING:
    from hermes_cli.tui.widgets import CopyableBlock, CopyableRichLog, MathBlockWidget, MessagePanel, ReasoningPanel, StreamingCodeBlock

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level configuration
# ---------------------------------------------------------------------------

MARKDOWN_ENABLED: bool = (
    os.environ.get("HERMES_MARKDOWN", "1").strip() not in ("0", "false", "no")
)

# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------

_MAX_FOOTNOTES: int = 500
_MAX_CITATIONS: int = 500
_MAX_MATH_LINES: int = 10_000
_MAX_CODE_FENCE_BUFFER: int = 500

# I-1: canonical site names for _dup_trace — also exported for test assertions.
_DUP_TRACE_SITES: tuple[str, ...] = (
    "prose_main",          # _write_prose
    "footnote_divider",    # _render_footnote_section — divider line
    "footnote_ref",        # _render_footnote_section — superscript + body
    "math_sync_unicode",   # _flush_math_block sync fallback (both branches)
    "math_unicode_late",   # _mount_math_unicode (late via call_from_thread)
    "ansi_block_fallback", # _flush_code_fence_buffer — mount failed, multi-line
    "ansi_block_single",   # _flush_code_fence_buffer — single-line prose path
    "hr",                  # _emit_rule
)

# Matches opening fence: ```lang or ~~~lang (3+ backticks or tildes)
# Group 1: fence chars (length = fence depth)
# Group 2: language specifier (may be empty string)
_FENCE_OPEN_RE = re.compile(r"^(`{3,}|~{3,})(\S*)\s*$")

# Matches closing fence (no language specifier)
# Group 1: fence chars
_FENCE_CLOSE_RE = re.compile(r"^(`{3,}|~{3,})\s*$")
_INDENTED_CODE_RE = re.compile(r"^(?: {4}|\t)(.*)$")
_SOURCE_KEYWORD_RE = re.compile(
    r"\b(class|public|private|protected|static|void|func|function|def|return|import|from|package|const|let|var|fn|use|SELECT|INSERT|CREATE|UPDATE)\b"
)
_SOURCE_COMMAND_RE = re.compile(
    r"^(javac|java|python|python3|node|npm|yarn|pnpm|pip|pip3|pytest|cargo|go|git|make|uv|bash|sh)\b"
)
_LATEX_COMMAND_RE = re.compile(r"\\[A-Za-z]+(?:\*|(?:\{|\[|_|\^))?")
_LIST_PREFIX_RE = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+(?=\S)")
# SECT-1/2: matches section-rule lines (`── TEXT ──`, `── TEXT ━━`, `── TEXT ══`, `== TEXT ==`).
# ASCII `--` is intentionally excluded — collides with markdown setext H2 and `--flag` text.
_SECTION_RULE_RE = re.compile(
    r"^\s*(?:[─━═]{2,}|==+)\s+\S.*?\s+(?:[─━═]{2,}|==+)\s*$"
)
_CODE_INTRO_LABEL_RE = re.compile(
    r"^(?:to run it|run it|output|result|results|response|command|commands|example|examples|stderr|stdout|log|logs)\s*:$",
    re.IGNORECASE,
)
_INLINE_CODE_LABEL_RE = re.compile(
    r"^(to run it|run it|output|result|results|response|command|commands|example|examples|stderr|stdout|log|logs)\s*:\s*(.+)$",
    re.IGNORECASE,
)

# Same pattern as rich_output._MD_HR_RE — standalone HR line
# Also matches Unicode box-drawing ─{3,} separators emitted by LLMs
_HR_RE = re.compile(r"^(-{3,}|\*{3,}|_{3,}|─{3,})$")
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)")  # mirrors agent.rich_output._MD_HEADING_RE
_ASSIGN_LIKE_RE = re.compile(r'^\s*\w+\s*=\s*\S')

# Footnote definition line — [^N]: text — collected and suppressed in NORMAL state
_FOOTNOTE_DEF_RE = re.compile(r'^\s*\[\^(\d{1,4})\]:\s*(.*)')

# Citation tag: [CITE:N Title — https://url] — suppress and collect
# Also accepts ': https://' (colon separator) for model variants that omit the em-dash.
_CITE_RE = re.compile(
    r'^\[CITE:(\d{1,4})\s+(.+?)(?:\s+\u2014\s+|:\s+)(https?://\S+)\]$'
)
# Detects the opening of a multi-line CITE block.
_CITE_OPEN_RE = re.compile(r'^\[CITE:\d{1,4}\s+')

# Block math delimiters — checked BEFORE fence detection to avoid $$ colliding with _FENCE_OPEN_RE
_BLOCK_MATH_OPEN_RE = re.compile(
    r"^\$\$\s*$"
    r"|^\\\[\s*$"
    r"|^\\begin\{(equation|align|gather|multline|eqnarray)\*?\}\s*$"
)
_BLOCK_MATH_CLOSE_RE = re.compile(
    r"^\$\$\s*$"
    r"|^\\\]\s*$"
    r"|^\\end\{(equation|align|gather|multline|eqnarray)\*?\}\s*$"
)
# Single-line: $$expr$$ on one line (no newline inside)
_BLOCK_MATH_ONELINE_RE = re.compile(r"^\$\$(.+)\$\$\s*$")
# Single-line: \[expr\] on one line
_BLOCK_MATH_ONELINE_BRACKET_RE = re.compile(r"^\\\[(.+)\\\]\s*$")
# Multi-line display math with content on the opener / closer line:
#   $$x + y
#   = z$$
# and the analogous \[...\] form.
_BLOCK_MATH_OPEN_DOLLAR_HEAD_RE = re.compile(r"^\$\$(.*)$")
_BLOCK_MATH_CLOSE_DOLLAR_TAIL_RE = re.compile(r"^(.*?)\$\$\s*$")
_BLOCK_MATH_OPEN_BRACKET_HEAD_RE = re.compile(r"^\\\[(.*)$")
_BLOCK_MATH_CLOSE_BRACKET_TAIL_RE = re.compile(r"^(.*?)\\\]\s*$")

# Inline $$expr$$ embedded within a prose line (text before/after $$)
_INLINE_DOUBLE_MATH_RE = re.compile(r"\$\$([^$\n]+)\$\$")

# Inline math: $expr$ in prose — conservative, requires math indicators
_INLINE_MATH_RE = re.compile(
    r"(?<!\$)\$"          # open $, not preceded by $
    r"([^$\n]{1,120})"    # content: 1–120 chars, no newline
    r"(?<!\s)\$"          # close $, not preceded by whitespace
)

# H-ST-2: emoji helpers imported from _dedup_utils (single source of truth).
from hermes_cli.tui._dedup_utils import (  # noqa: E402
    _EMOJI_RE,
    _EMOJI_BASE,
    _EMOJI_MOD,
    _TRAILING_EMOJI_RE,
    _normalise_trailing_emoji,
    _strip_trailing_emoji_shortcodes,
)


def _substitute_unicode_shortcodes(
    plain: str,
    rich_text: "Text",
    registry: "object | None",
    *,
    skip_image_claimed: bool = False,
) -> "tuple[str, Text]":
    """Replace :shortcode: tokens with Unicode glyphs.

    When *skip_image_claimed* is True, names present in *registry* are left
    untouched so the caller (e.g. _write_prose_inline_emojis) can still emit
    them as image spans. Otherwise image-claimed names are also converted —
    prose call sites are normally mutually exclusive with the image path.
    Unknown shortcodes pass through as literals so coverage gaps remain visible.
    Returns (new_plain, new_rich_text); fast-path returns same objects unchanged.
    """
    if ":" not in plain:
        return plain, rich_text
    matches = list(_EMOJI_RE.finditer(plain))
    if not matches:
        return plain, rich_text

    from hermes_cli.tui.emoji_registry import shortcode_to_unicode

    plan: list[tuple[int, int, str]] = []
    for m in matches:
        name = m.group(1).lower()
        if skip_image_claimed and registry is not None and registry.get(name) is not None:
            continue
        glyph = shortcode_to_unicode(name)
        if glyph is None:
            continue
        plan.append((m.start(), m.end(), glyph))

    if not plan:
        return plain, rich_text

    new_plain = plain
    new_rich = rich_text.copy()
    for start, end, glyph in reversed(plan):
        new_plain = new_plain[:start] + glyph + new_plain[end:]
        head = new_rich[:start]
        tail = new_rich[end:]
        head.append(glyph)
        head.append(tail)
        new_rich = head
    return new_plain, new_rich


# L-ST-6: _math_renderer singleton removed; factory delegates to math_renderer module.

def _get_math_renderer():
    """Accessor shim; delegates to render_unicode_math/render_block_math."""
    from hermes_cli.tui.math_renderer import _get_math_renderer as _mr
    return _mr()

# ---------------------------------------------------------------------------
# §5.11.1 ANSI literal replacement
# ---------------------------------------------------------------------------

_LITERAL_ANSI_RE = re.compile(r"(?:\\x1b|\\033|\\u001b|\\e)\[[0-9;?]*[a-zA-Z]")

# ISPD-1: _EMOJI_BASE, _EMOJI_MOD, _TRAILING_EMOJI_RE, _normalise_trailing_emoji imported above (H-ST-2).

from hermes_cli.tui._dedup_utils import _ring_norm  # noqa: E402  # M-SR-6: single-source _ring_norm


# CSDP-1: stray role-avatar glyph prefix sanitiser
# STR2-3: narrowed to same _EMOJI_BASE allowlist as _TRAILING_EMOJI_RE.
_SECTION_TITLE_RE = re.compile(r"^[A-Z0-9][A-Z0-9 \-—:'\"().]{3,}$")
_STRAY_ROLE_GLYPH_RE = re.compile(rf"^({_EMOJI_BASE})\s(?=[A-Z0-9])")

# CSDP-2: bounded ring for cross-section dup detection
# L-ST-1: _DUP_BODY_MIN_LEN removed from production code; import from tests/tui/_streaming_test_fixtures.py
_COMMIT_RING_SIZE = 64  # EOPD-2: widened ring for commit_paragraph
_SHORT_LINE_DUP_ALLOWLIST: "frozenset[str]" = frozenset({
    "---",  # also caught by _SECTION_RULE_RE below; kept as explicit fast-path
    "----", "—", "──", "‧", "›", "•", "⋯",
})
_EMOJI_SHORTCODE_RE = re.compile(r"^:[a-z0-9_+\-]+:$")


def _is_dedup_candidate(plain: str) -> bool:
    """EOPD-2: return True if `plain` is substantial enough to participate in ring dedup.

    Excludes separators, pure punctuation, and emoji shortcodes so short structural
    lines do not bloat or mis-hit the ring.
    """
    stripped = plain.strip()
    if not stripped:
        return False
    if stripped in _SHORT_LINE_DUP_ALLOWLIST:
        return False
    if _SECTION_RULE_RE.match(stripped):
        return False
    if all(not ch.isalnum() for ch in stripped):
        return False
    if _EMOJI_SHORTCODE_RE.match(stripped):
        return False
    return True


def _strip_stray_role_glyph_prefix(plain: str, rich_text: "Text") -> "tuple[str, Text]":
    """Strip a single leading isolated-emoji-codepoint from section-title prose lines.

    Only strips when the remainder matches _SECTION_TITLE_RE (ALL-CAPS, ≥4 chars).
    Fast path: returns (plain, rich_text) unchanged when no match.

    INVARIANT (STR3-14): m.end() is a codepoint index. plain and rich_text.plain
    must share codepoint indexing — both are Python str / Rich Text, both indexed
    by codepoint, so the offset aligns. Do NOT switch either to byte indexing
    without revisiting this slice.
    """
    # STR2-9: bail early if rich_text.plain and plain have diverged (e.g. ANSI-stripped paths).
    if len(rich_text.plain) != len(plain):
        _log.debug("codepoint length mismatch in _strip_stray_role_glyph_prefix")
        return plain, rich_text
    m = _STRAY_ROLE_GLYPH_RE.match(plain)
    if not m:
        return plain, rich_text
    tail = plain[m.end():]
    if not _SECTION_TITLE_RE.match(tail):
        return plain, rich_text
    offset = m.end()
    return tail, rich_text[offset:]


def _replace_ansi_literals(text: str) -> str:
    """Replace literal \\x1b[...X strings with dim bracket notation [?...X]."""
    def _replace(m: re.Match) -> str:
        # STR3-17: find the [ bracket regardless of prefix length (\e=2, \033=4, \x1b=4, =6).
        bracket_pos = m.group(0).index("[")
        seq = m.group(0)[bracket_pos:]  # remaining is [...]X
        return f"[?{seq}]"
    return _LITERAL_ANSI_RE.sub(_replace, text)


# ---------------------------------------------------------------------------
# §5.11.2 InlineCodeFence — numbered-line code widget
# ---------------------------------------------------------------------------

_NUMBERED_LINE_RE = re.compile(r"^\s*\d{1,3}\s*\|\s+\S")



class InlineCodeFence(Widget):
    """Inline code fence widget for numbered-line code in prose.

    Detected when ≥ 2 consecutive lines match `^\\s*\\d{1,3}\\s*|\\s+\\S`.
    Rendered as a dim left-bordered block.
    """

    DEFAULT_CSS = """
    InlineCodeFence {
        padding: 0 0 0 2;
        margin: 0 0 1 0;
        height: auto;
    }
    """
    # Note: border-left is in hermes.tcss (uses $text-muted CSS var which
    # cannot be referenced in DEFAULT_CSS at parse time — TCSS variable gotcha)

    def __init__(self, lines: list[str], **kwargs) -> None:
        super().__init__(**kwargs)
        self._lines = lines

    def compose(self) -> ComposeResult:
        from textual.widgets import Static
        t = Text()
        for ln in self._lines:
            t.append(ln + "\n", style="dim")
        yield Static(t)

# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------

def _is_horizontal_rule(line: str) -> bool:
    return bool(_HR_RE.match(strip_ansi(line).strip()))


def _resolve_log_width(log_widget: "Any") -> int:
    """Resolve the width used by CopyableRichLog.write(), including layout chrome."""
    if isinstance(log_widget, _DimRichLogProxy):
        log_widget = log_widget._log
    render_width = getattr(log_widget, "_render_width", None)
    if isinstance(render_width, int) and render_width > 0:
        return render_width
    try:
        region_w = log_widget.scrollable_content_region.width
    except Exception:  # il-ex-1-exempt: swallow
        region_w = 0  # widget not yet laid out — dimension unavailable
    if region_w > 0:
        return region_w
    try:
        size_w = log_widget.size.width
    except Exception:  # il-ex-1-exempt: swallow
        size_w = 0  # widget not yet laid out — dimension unavailable
    if size_w > 0:
        return size_w
    try:
        # Same pre-layout fallback as CopyableRichLog.write():
        # app width minus scrollbar + prose margins.
        return max(log_widget.app.size.width - 6, 20)
    except Exception:  # il-ex-1-exempt: swallow
        return 80  # app not available pre-mount — use safe default


@lru_cache(maxsize=4)
def _make_rule_cached(w: int) -> "Text":
    """Return a dim rule of width w.  Cached by width (M-ST-10)."""
    return Text("─" * w, style="dim")


def _make_rule(log_widget: "Any") -> "Text":
    """Return a dim rule sized to the log widget width, not the terminal width.

    Caps the width at `app.size.width - 5` to account for CopyableBlock margin
    (0 2 = 4) + OutputPanel scrollbar (1). Observed overflow: `scrollable_
    content_region.width` can briefly report the pre-chrome width during
    reflow, letting the rule spill under the scrollbar / outside the viewport.

    M-ST-10: delegates to _make_rule_cached(w) so repeated calls with the same
    width return the same cached Text object.
    """
    w = _resolve_log_width(log_widget)
    if w <= 0:
        try:
            w = log_widget.app.size.width
        except Exception:  # il-ex-1-exempt: swallow
            w = 80  # app not available pre-mount
    try:
        app_cap = max(log_widget.app.size.width - 6, 20)
        w = min(w, app_cap)
    except Exception:  # il-ex-1-exempt: swallow
        pass  # app size unavailable; skip cap — rule may overflow by ≤6 cells
    _log.debug("[STREAM-RULE] width=%d writer_width=%s",
               w, getattr(log_widget, "_render_width", None))
    return _make_rule_cached(w)


class _FrozenReflowState:
    """Frozen HR/footnote-divider reflow state for a detached InlineProseLog.

    CHR-1/FDR-3: when ResponseFlowEngine moves to a new prose section,
    _sync_prose_log snapshots the old section's log arrays here so the old
    InlineProseLog can self-reflow on future resize events even after
    _response_engine has been cleared.
    """

    __slots__ = ("_log_texts", "_log_plains", "_hr_indices", "_fd_indices")

    def __init__(
        self,
        log_texts: "list",
        log_plains: "list",
        hr_indices: "set",
        fd_indices: "set",
    ) -> None:
        self._log_texts: list = list(log_texts)
        self._log_plains: list = list(log_plains)
        self._hr_indices: set = set(hr_indices)
        self._fd_indices: set = set(fd_indices)

    def reflow(self, log_widget: "Any", new_width: int) -> None:
        """Re-derive HRs and footnote dividers at *new_width* and replay log_widget."""
        if new_width <= 0:
            return
        if getattr(log_widget, "_inline_lines", None):
            return

        changed = False

        # HR pass (CHR-1): apply app-cap via _make_rule
        if self._hr_indices:
            live = {
                i for i in self._hr_indices
                if i < len(self._log_plains) and self._log_plains[i] == "---"
            }
            self._hr_indices = live
            if live:
                rule = _make_rule(log_widget)
                target_w = len(getattr(rule, "plain", str(rule)))
                sample = self._log_texts[next(iter(live))]
                current_w = len(getattr(sample, "plain", str(sample)))
                if current_w != target_w:
                    for idx in live:
                        # il-stream-2-exempt: _FrozenReflowState owns its own arrays (not engine's)
                        self._log_texts[idx] = rule
                    changed = True

        # Footnote-divider pass (FDR-3): full new_width, no app cap
        if self._fd_indices:
            from rich.text import Text as _RichText
            live = {i for i in self._fd_indices if i < len(self._log_plains)}
            self._fd_indices = live
            if live:
                new_sep = _RichText("─" * new_width, style="dim")
                for idx in live:
                    # il-stream-2-exempt: _FrozenReflowState owns its own arrays (not engine's)
                    self._log_texts[idx] = new_sep
                    # il-stream-2-exempt: _FrozenReflowState owns its own arrays (not engine's)
                    self._log_plains[idx] = "─" * new_width
                changed = True

        if changed:
            log_widget.clear()
            for t, p in zip(self._log_texts, self._log_plains):
                log_widget.write_with_source(t, p)


def _detect_lang(code: str) -> str:
    """Best-effort language detection for fences with no language specifier."""
    stripped = code.strip()
    if not stripped:
        return "text"

    # Diff detection — must come before language heuristics so `+def ...` lines
    # don't trigger the Python fast-path.  Without this, diff output gets lexed
    # as Python: `+` becomes a unary operator, `+def` is invalid → no syntax
    # highlighting, wrong bg on affected lines.
    lines = stripped.splitlines()
    nonempty = [l for l in lines if l.strip()]
    if nonempty:
        # Count lines starting with +/- (unified diff markers).
        # In Python source, +/- only appear as mid-line operators, never at col 0.
        # Threshold 35%: pure diff ≈100%, mixed diff ≈50-70%, regular code ≈0%.
        diff_markers = sum(
            1 for l in nonempty
            if l[0] == "+"
        ) + sum(
            1 for l in nonempty
            if l[0] == "-" and not l.startswith("---")
        ) + sum(1 for l in nonempty if l.startswith("@@"))
        if diff_markers >= len(nonempty) * 0.35:
            return "diff"

    # Fast-path heuristics for short snippets where Pygments guess_lexer()
    # often falls back to plain text.
    if any(token in code for token in ("System.out.", "public class ", "String[] args", "import java.", "package ")):
        return "java"
    if any(token in code for token in ("def ", "__name__ == ", "print(", "import ", "from ")):
        return "python"
    if all(
        line.strip() == "" or _SOURCE_COMMAND_RE.match(line.strip())
        for line in stripped.splitlines()
    ):
        return "bash"

    try:
        from pygments.lexers import guess_lexer  # type: ignore[import-untyped]
        lexer = guess_lexer(code)
        return lexer.aliases[0] if lexer.aliases else "text"
    except Exception:  # il-ex-1-exempt: swallow
        # pygments.ClassNotFound / any lexer detection failure — plain text is the safe fallback
        return "text"



def _looks_like_source_line(raw: str) -> bool:
    stripped = raw.strip()
    if not stripped:
        return False
    # TeX/LaTeX often contains braces, backslash commands, and `=` / `+`
    # operators that look source-ish to the generic heuristic below. If we
    # classify those lines as code, assistant math falls into numbered/code
    # blocks instead of the prose/math path.
    if (
        stripped.startswith(("$$", r"\[", r"\(", r"\begin{"))
        or (
            "\\" in stripped
            and (
                _LATEX_COMMAND_RE.search(stripped) is not None
                or any(tok in stripped for tok in ("\\frac", "\\left", "\\right", "\\mathbf", "\\math"))
            )
        )
    ):
        return False
    if stripped.endswith(":"):
        return False
    if _LIST_PREFIX_RE.match(raw):
        return False
    if " - " in stripped or " – " in stripped:
        return False
    if _SOURCE_COMMAND_RE.match(stripped):
        return True
    if _SOURCE_KEYWORD_RE.search(stripped):
        return True
    if any(tok in raw for tok in ("{", "}", "();", ");", "->", "::", "#include", "System.out.", "fmt.", "println!")):
        return True
    if _ASSIGN_LIKE_RE.match(raw) and "==" not in raw and len(stripped.split()) <= 6:
        return True
    return False


def _is_code_intro_label(line: str) -> bool:
    return bool(_CODE_INTRO_LABEL_RE.match(line.strip()))


# ---------------------------------------------------------------------------
# List continuation indent helpers
# ---------------------------------------------------------------------------

_MD_UL_RE = re.compile(r"^(\s*)([-*+])\s+(.+)")
_MD_OL_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.+)")
# Matches a single short token (1-4 chars) followed by whitespace+content.
# Used with cell_len() to detect wide-cell emoji bullets vs. ASCII prefixes.
_MD_EMOJI_BULLET_RE = re.compile(r"^(\S{1,4})\s+(\S.*)$")

# Approximate available width for pre-wrapping list items.
# Accounts for CopyableBlock margin (0 2 = 4 chars) + scrollbar (1 char).
_LIST_WRAP_WIDTH = 75


def _detect_list_cont_indent(line: str) -> str:
    """Return continuation indent string if *line* is a list item, else ``""``."""
    m = _MD_UL_RE.match(line)
    if m:
        return " " * (len(m.group(1)) + 2)  # indent + bullet+spc
    m = _MD_OL_RE.match(line)
    if m:
        return " " * (len(m.group(1)) + len(m.group(2)) + 2)  # indent + num+dot+spc
    # Wide-cell emoji bullet: cell_len > len() discriminates emoji from ASCII.
    # ASCII chars have cell_len == len(); emoji have cell_len > len().
    # This prevents short ASCII words like "hi" from false-positive matching.
    m = _MD_EMOJI_BULLET_RE.match(line)
    if m:
        prefix = m.group(1)
        prefix_cells = cell_len(prefix)
        if 2 <= prefix_cells <= 4 and prefix_cells > len(prefix):
            return " " * (prefix_cells + 1)
    return ""


def _apply_cont_indent(line: str, indent: str, width: int = _LIST_WRAP_WIDTH) -> str:
    """Pre-wrap *line* with hanging *indent* so indent survives RichLog wrapping."""
    if not indent:
        return line
    visual_line_len = cell_len(strip_ansi(line))
    if visual_line_len <= width:
        return line
    # Pre-wrap: first line up to (width), rest at (width - cell_len(indent))
    first_width = width
    rest_width = max(width - cell_len(indent), 20)  # STR3-15: cell_len not len()
    words = line.split(" ")
    out_lines: list[str] = []
    cur = ""
    cur_vis = 0
    limit = first_width
    for word in words:
        wlen = cell_len(word)
        if cur:
            if cur_vis + 1 + wlen > limit:
                out_lines.append(cur)
                limit = rest_width
                cur = indent + word
                cur_vis = cell_len(indent) + wlen
            else:
                cur += " " + word
                cur_vis += 1 + wlen
        else:
            cur = word
            cur_vis = wlen
    if cur:
        out_lines.append(cur)
    return "\n".join(out_lines)


def _apply_cont_indent_ansi(line: str, indent: str, width: int = _LIST_WRAP_WIDTH) -> str:
    """Pre-wrap an ANSI-rendered list line with hanging *indent*.

    Like _apply_cont_indent but uses strip_ansi for word-width measurement so
    ANSI escape sequences don't inflate estimates. Call this AFTER apply_block_line
    and apply_inline_markdown, not before.
    """
    if not indent:
        return line
    visual_line_len = cell_len(strip_ansi(line))
    if visual_line_len <= width:
        return line
    first_width = width
    rest_width = max(width - cell_len(indent), 20)  # STR3-15: cell_len not len()
    words = line.split(" ")
    out_lines: list[str] = []
    cur = ""
    cur_vis = 0
    limit = first_width
    for word in words:
        wlen = cell_len(strip_ansi(word))  # ANSI- and wide-char-aware visual width
        if cur:
            if cur_vis + 1 + wlen > limit:
                out_lines.append(cur)
                limit = rest_width
                cur = indent + word
                cur_vis = cell_len(indent) + wlen
            else:
                cur += " " + word
                cur_vis += 1 + wlen
        else:
            cur = word
            cur_vis = wlen
    if cur:
        out_lines.append(cur)
    return "\n".join(out_lines)


# ---------------------------------------------------------------------------
# _DimRichLogProxy
# ---------------------------------------------------------------------------

class _DimRichLogProxy:
    """Proxy around CopyableRichLog that injects dim italic on every prose write.

    Used by ReasoningFlowEngine so ResponseFlowEngine.process_line() logic
    runs unchanged, but every write_with_source() call wraps text in dim italic
    and appends to panel._plain_lines instead of the log's internal list.
    """

    def __init__(self, real_log: "CopyableRichLog", plain_list: list[str]) -> None:
        self._log = real_log
        self._plain_list = plain_list

    @staticmethod
    def _dim_italic(text: "Text") -> "Text":
        """Wrap text in dim italic; bold spans get 'not dim' so they stay readable."""
        from rich.style import Style
        from rich.text import Text as RichText
        wrapped = RichText(style="dim italic")
        wrapped.append_text(text)
        for span in list(wrapped.spans):
            style = span.style
            if isinstance(style, str):
                style = Style.parse(style)
            if style.bold:
                wrapped.spans.append(type(span)(span.start, span.end, Style(dim=False)))
        return wrapped

    def write_with_source(self, text: "Text", plain: str) -> None:
        wrapped = self._dim_italic(text)
        self._log.write(wrapped, expand=True)
        self._plain_list.append(plain)

    def write(self, renderable, **kw) -> None:
        raise NotImplementedError(
            "_DimRichLogProxy.write removed — callers must use write_with_source "
            "(I-1 chokepoint discipline). See AUD4-ST M-ST4-9."
        )

    def write_inline(self, spans) -> None:
        """Forward to the wrapped log with TextSpan content wrapped in dim italic.

        ImageSpans pass through unchanged. Plain text equivalent is appended to
        _plain_list so copy buffer stays consistent.
        """
        from hermes_cli.tui.inline_prose import ImageSpan, TextSpan

        wrapped: list[object] = []
        plain_parts: list[str] = []
        for span in spans:
            if isinstance(span, TextSpan):
                wrapped.append(TextSpan(text=self._dim_italic(span.text)))
                plain_parts.append(span.text.plain)
            elif isinstance(span, ImageSpan):
                wrapped.append(span)
                plain_parts.append(getattr(span, "alt_text", "") or "")
            else:
                wrapped.append(span)
        self._log.write_inline(wrapped)
        self._plain_list.append("".join(plain_parts))
        return True  # H-ST-3: signal successful write to commit_paragraph

    def clear(self) -> None:
        """STR2-23: clear the backing log AND reset _plain_list so copy buffer stays consistent."""
        self._log.clear()
        self._plain_list.clear()

    def __getattr__(self, name: str):
        return getattr(self._log, name)


# ---------------------------------------------------------------------------
# _LineClassifier
# ---------------------------------------------------------------------------

class _LineClassifier:
    """Pure line-type detection for ResponseFlowEngine.process_line().

    Wraps module-level regexes and predicate functions.  Holds no mutable
    state — every method is a pure function of its arguments.
    """

    def is_footnote_def(self, raw: str) -> "tuple[str, str] | None":
        m = _FOOTNOTE_DEF_RE.match(raw)
        if m:
            return m.group(1), m.group(2).strip()
        return None

    def is_footnote_continuation(self, raw: str, footnote_open: bool) -> bool:
        return bool(footnote_open and (raw.startswith("    ") or raw.startswith("\t")))

    def is_citation(self, raw: str) -> "tuple[int, str, str] | None":
        m = _CITE_RE.match(raw.strip())
        if m:
            return int(m.group(1)), m.group(2).strip(), m.group(3)
        return None

    def is_fence_open(self, raw: str) -> "tuple[str, str, int] | None":
        m = _FENCE_OPEN_RE.match(raw.strip())
        if m:
            lang = m.group(2).strip() if m.group(2) else ""
            return lang, m.group(1)[0], len(m.group(1))
        return None

    def is_fence_close(self, raw: str, fence_char: str, fence_depth: int) -> bool:
        m = _FENCE_CLOSE_RE.match(raw.strip())
        return bool(m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_depth)

    def is_indented_code(self, raw: str) -> "str | None":
        m = _INDENTED_CODE_RE.match(raw)
        return m.group(1) if m else None

    def is_block_math_oneline(self, raw: str) -> "str | None":
        stripped = raw.strip()
        m = _BLOCK_MATH_ONELINE_RE.match(stripped) or _BLOCK_MATH_ONELINE_BRACKET_RE.match(stripped)
        return m.group(1) if m else None

    def is_block_math_open(self, raw: str) -> bool:
        return bool(_BLOCK_MATH_OPEN_RE.match(raw.strip()))

    def is_block_math_close(self, raw: str) -> bool:
        return bool(_BLOCK_MATH_CLOSE_RE.match(raw.strip()))

    def block_math_open_with_head(self, raw: str) -> "tuple[str, str] | None":
        stripped = raw.strip()
        m = _BLOCK_MATH_OPEN_DOLLAR_HEAD_RE.match(stripped)
        if m is not None:
            return "$$", m.group(1)
        m = _BLOCK_MATH_OPEN_BRACKET_HEAD_RE.match(stripped)
        if m is not None:
            return r"\[", m.group(1)
        if stripped.startswith(r"\begin{"):
            return "env", ""
        return None

    def block_math_close_with_tail(self, raw: str, delim: str) -> "str | None":
        stripped = raw.strip()
        if delim == "$$":
            m = _BLOCK_MATH_CLOSE_DOLLAR_TAIL_RE.match(stripped)
            return m.group(1) if m is not None else None
        if delim == r"\[":
            m = _BLOCK_MATH_CLOSE_BRACKET_TAIL_RE.match(stripped)
            return m.group(1) if m is not None else None
        if delim == "env" and _BLOCK_MATH_CLOSE_RE.match(stripped):
            return ""
        return None

    def is_inline_code_label(self, raw: str) -> "tuple[str, str] | None":
        m = _INLINE_CODE_LABEL_RE.match(raw.strip())
        if m:
            return m.group(1), m.group(2).strip()
        return None

    def is_code_intro_label(self, raw: str) -> bool:
        return _is_code_intro_label(raw)

    def is_horizontal_rule(self, raw: str) -> bool:
        return _is_horizontal_rule(raw)

    def looks_like_source_line(self, raw: str) -> bool:
        return _looks_like_source_line(raw)


# ---------------------------------------------------------------------------
# ResponseFlowEngine
# ---------------------------------------------------------------------------

class ResponseFlowEngine:
    """Stateful per-turn markdown processor for TUI streaming output.

    One instance per MessagePanel (per assistant turn).  Created in
    MessagePanel.on_mount() so self.app is available.

    Receives complete lines from LiveLineWidget._commit_lines(); routes
    prose to the panel's CopyableRichLog and code to StreamingCodeBlock widgets.

    Wraps agent.rich_output.StreamingBlockBuffer for block-level state.
    Wraps apply_inline_markdown() and apply_block_line() for line-level prose.

    Threading: this class is single-consumer. `feed`, `process_line`,
    `_mount_code_block`, and the `_detached` flag are all owned by exactly one
    thread (the IOService consumer). If multi-thread access is ever introduced,
    add explicit locking — current code is **not** thread-safe.
    """

    _MAX_EMOJI_MOUNTS: int = 50
    # M-ST-5: set to True in test fixtures to promote I-3 skew from WARNING to AssertionError.
    # Never set in production.
    _STRICT_INVARIANT: bool = False

    # R-B1 follow-up: structured commit-site logging (I-1).
    # Flip True via HERMES_DUP_TRACE=1 env var or directly in tests.
    _DUP_TRACE_ENABLED: bool = False
    # L-ST-5: _DUP_TRACE_SITES class re-export removed; import from module directly.

    def _init_fields(self) -> None:
        """Initialise all app-independent instance fields.

        Called first by __init__ and by ReasoningFlowEngine.__init__ so that
        every field is guaranteed to exist regardless of which subclass is
        constructed.  ReasoningFlowEngine overrides a subset of these after
        calling _init_fields().
        """
        from agent.rich_output import StreamingBlockBuffer
        self._block_buf: "StreamingBlockBuffer" = StreamingBlockBuffer()
        self._state: Literal["NORMAL", "IN_CODE", "IN_INDENTED_CODE", "IN_MATH"] = "NORMAL"
        self._fence_opened_at: float | None = None
        self._fence_char: str = "`"
        self._fence_depth: int = 3
        self._active_block: "StreamingCodeBlock | None" = None
        self._first_fence_in_turn: bool = True  # D5: fence-open entrance cue gate
        self._math_lines: list[str] = []
        self._math_env: str = ""
        self._math_delim: str = ""
        self._math_enabled: bool = True
        self._math_renderer_mode: str = "auto"
        self._math_dpi: int = 150
        self._math_max_rows: int = 12
        self._mermaid_enabled: bool = True
        self._prev_raw: str = ""
        self._pending_code_intro: bool = False
        self._prose_section_counter: int = 0
        self._list_cont_indent: str = ""
        self._footnote_defs: dict[str, str] = {}
        self._footnote_order: list[str] = []
        self._footnote_def_open: str | None = None
        self._partial: str = ""
        self._detached: bool = False
        self._emoji_mounts: int = 0
        self._last_prose_plain: "str | None" = None  # STR2-15: canonical init (was getattr-guarded)
        self._cite_entries: dict[int, tuple[str, str]] = {}
        self._cite_order: list[int] = []
        self._citations_enabled: bool = True
        self._mount_media_callback: "Callable[[str, str], None] | None" = None
        self._inline_media_callback: "Callable[[str], None] | None" = None
        self._emitted_media_urls: set[str] = set()
        self._emoji_registry = None
        self._emoji_images_enabled: bool = True
        self._prose_callback: "Callable[[str], None] | None" = None
        self._code_fence_buffer: list[str] = []
        self._clf: _LineClassifier = _LineClassifier()
        self._dropped_citation_count: int = 0
        self._cite_partial_buf: "list[str] | None" = None  # buffer for multi-line [CITE:…] blocks
        # R-B1: parallel tracking for committed prose logical lines.
        # _logical_index increments on every primary prose-line commit (one per \n-delimited chunk).
        # _log_texts[i] / _log_plains[i] mirror the i-th committed line for late-arriving idempotent updates.
        # Late-arriving writes (from call_from_thread callbacks) MUST route through
        # _apply_write_to_log() rather than calling _prose_log.write* directly, to prevent duplication.
        self._logical_index: int = 0
        self._log_texts: list["Text"] = []
        self._log_plains: list[str] = []
        # CHR-1: indices of committed standalone HR entries; re-derived to the
        # current prose-log width on resize. Combined heading+rule entries
        # (the `_pending_heading is not None` branch in `_emit_rule`) are
        # excluded — the bundled Strip can't be rule-portion-only rewritten.
        self._hr_logical_indices: set[int] = set()
        # FDR-1: indices of committed footnote-divider entries; re-derived to
        # the current prose-log width on resize (separate set from HR indices).
        self._footnote_divider_indices: set[int] = set()
        self._last_prose_idx: "int | None" = None  # index of most-recently committed non-blank prose line
        self._tracked_prose_log: "object | None" = None  # identity tracker; reset state on switch
        self._pending_heading: "tuple[Text, str] | None" = None
        # (rich_text, plain) — stashed ATX heading awaiting possible rule merge
        # String-quoted because response_flow.py has no `from __future__ import annotations`
        # and Text is imported under TYPE_CHECKING.
        # SCP-2: cumulative-prefix defensive guard (belt + braces behind SCP-1 normalizer)
        self._guard_last_plain: Optional[str] = None  # None = not yet armed this turn
        self._scp2_passthrough_norm: Optional[str] = None  # set by SCP-2 when it pre-adds; cleared by commit_paragraph
        self._guard_tracking: bool = False               # True once a prefix extension observed
        # H-DUP-1: replay flag — True during _replay_log_no_inline; gates _guard_cumulative_prefix
        self._scp_in_replay: bool = False
        # CSDP-2: bounded ring for cross-section exact-match dedup (tracking-False re-emissions)
        # D-4 (I-2 FIFO): dict-ordered-set replaces deque; FIFO eviction via _ring_add/_ring_rewrite.
        self._dup_body_ring: dict[str, None] = {}
        self._dup_body_ring_maxlen: int = _COMMIT_RING_SIZE
        # SECT-2: trailing blank after section rule
        self._section_rule_pending_blank: bool = False
        self._injecting_section_blank: bool = False  # re-entry guard for injected blank
        # STR5-7: flag set by _handle_unknown_state; suppresses _prev_raw update in finally
        self._recovery_happened: bool = False
        # STR5-11: cooldown for process_line entry warning on unexpected state
        self._process_line_warn_at: float = 0.0

    def _reset_fence_state(self) -> None:
        """Drop fence-timer + per-fence config. Idempotent. Safe from any state."""
        self._fence_opened_at = None
        self._fence_char = "`"   # reset to backtick default; avoids stale char on next fence
        self._fence_depth = 3    # reset to default; avoids stale depth on next fence

    def teardown(self) -> None:
        """TDB-E E-7: release strong references to DOM widgets and callbacks.

        Idempotent. Sets _detached=True so any late-arriving process_line/flush/feed
        becomes a no-op (existing guards at the entry of those methods)."""
        self._detached = True
        # M-ST-13: signal any in-flight math render worker to exit early.
        stop_event = getattr(self, "_math_render_stop_event", None)
        if stop_event is not None:
            stop_event.set()
        self._emoji_mounts = 0  # L-ST-3: reset so next turn starts with full emoji budget
        self._active_block = None
        # CHR-1: drop log → engine backref before forgetting the log identity.
        prev_log = self._tracked_prose_log
        if prev_log is not None and getattr(prev_log, "_response_engine", None) is self:
            prev_log._response_engine = None
        self._tracked_prose_log = None
        self._mount_media_callback = None
        self._inline_media_callback = None
        self._prose_callback = None
        self._emoji_registry = None
        self._pending_heading = None
        self._emitted_media_urls.clear()
        self._log_texts.clear()
        self._log_plains.clear()
        self._hr_logical_indices.clear()
        self._footnote_divider_indices.clear()
        self._cite_entries.clear()
        self._cite_order.clear()
        self._footnote_defs.clear()

    def __init__(self, *, panel: "MessagePanel") -> None:
        self._init_fields()
        self._panel = panel
        getter = getattr(type(panel), "current_prose_log", None)
        self._prose_log: "CopyableRichLog" = (
            panel.current_prose_log() if callable(getter) else panel.response_log
        )
        _app = getattr(panel, "app", None)
        self._skin_vars: dict[str, str] = (
            _app.get_css_variables()
            if _app is not None and hasattr(_app, "get_css_variables")
            else {}
        )
        self._pygments_theme: str = self._skin_vars.get("preview-syntax-theme", "monokai")
        self._math_enabled = getattr(_app, "_math_enabled", True)
        self._math_renderer_mode = getattr(_app, "_math_renderer", "auto")
        self._math_dpi = getattr(_app, "_math_dpi", 150)
        self._math_max_rows = getattr(_app, "_math_max_rows", 12)
        self._mermaid_enabled = getattr(_app, "_mermaid_enabled", True)
        self._citations_enabled = getattr(_app, "_citations_enabled", True)
        self._emoji_registry = getattr(_app, "_emoji_registry", None)
        self._emoji_images_enabled = getattr(_app, "_emoji_images_enabled", True)
        # I-1: instance-level shadow so env can be flipped between sessions.
        self._DUP_TRACE_ENABLED = is_truthy_env("HERMES_DUP_TRACE")

    def _dup_trace(self, site: str, plain: str) -> None:
        """I-1: log one DEBUG record per _commit_to_log call when tracing is enabled."""
        if not self._DUP_TRACE_ENABLED:
            return
        snippet = plain[:60].replace("\n", "\\n")
        _log.debug(
            "dup_trace site=%s logical_index=%d len_texts=%d plain=%r",
            site,
            self._logical_index,
            len(self._log_texts),
            snippet,
        )

    def _assert_log_invariant(self, site: str) -> None:
        """I-2: verify _log_texts/_log_plains parity after every commit or rewrite."""
        if len(self._log_texts) != len(self._log_plains):
            _log.warning(
                "log_invariant_violation site=%s len_texts=%d len_plains=%d",
                site,
                len(self._log_texts),
                len(self._log_plains),
            )
        # M-SR-5: I-3 (logical_index parity) check runs unconditionally — it is a
        # cheap integer compare and silent drift in production is what this gate
        # exists to detect. Verbose trace-only logging stays gated below.
        if len(self._log_texts) != self._logical_index:
            _log.warning(
                "I-3 divergence: site=%s logical_index=%d len_texts=%d",
                site,
                self._logical_index,
                len(self._log_texts),
            )
            if self._STRICT_INVARIANT:  # M-ST-5: raise in test mode to catch I-3 skew early
                raise AssertionError(
                    f"I-3 skew at {site}: logical_index={self._logical_index} "
                    f"len_texts={len(self._log_texts)}"
                )


    def commit_paragraph(
        self,
        rich_text: "Text",
        plain: str,
        *,
        kind: str,
        write_fn: "Callable[[Text, str], bool | None] | None" = None,
        skip_ring: bool = False,
    ) -> bool:
        """EOPD-1: canonical chokepoint for every prose/inline commit.

        STR5-2: single owner for ring populate + check. Every commit site routes here.

        Return False if the ring rejects the line as a dup, or if write_fn signals dup.
        Return True on successful commit.

        write_fn: if provided, called instead of write_with_source; must return True on
        successful append; any falsy value (False, None) is treated as dedup/skip and
        the index is not advanced.

        skip_ring: if True, skip both ring lookup and ring-add (used by rewrite paths
        like ISPD-1 and the scrolled-up rewrite_append branch — re-emitting the same
        normalised text is intentional there).

        kind="rewrite_append": visual-only write; does NOT advance _logical_index or
        append to _log_texts/_log_plains (M-SR-1: I-1 chokepoint for scrolled-up path).
        """
        if kind == "rewrite_append":
            # M-SR-1: route scrolled-up rewrite through the I-1 chokepoint without
            # mutating parallel-tracking state — the original commit already advanced
            # the index and appended to the log arrays.
            # M-ST-12: honour write_fn return — False signals the write was rejected
            # (e.g. by a dup guard); returning True unconditionally was wrong.
            if write_fn is not None:
                result = write_fn(rich_text, plain)
                return result is not False
            else:
                self._prose_log.write_with_source(rich_text, plain)
                return True

        _norm = _ring_norm(plain) if plain else plain
        # D-2 (I-1): ISPD-2 at single chokepoint — exact-equal adjacent dedup.
        # EOPD-2: separators, pure punctuation and emoji shortcodes may repeat.
        if self._log_plains and _is_dedup_candidate(plain) and self._log_plains[-1] == plain:
            _log.debug("ISPD-2 (commit_paragraph): exact-equal adjacent prose dup; dropping %r", plain[:40])
            return False
        # M-ST-1 (I-1): ISPD-1 centralised here as single chokepoint for trailing-emoji dedup.
        # Gated on kind in ("prose", "inline") only — "rewrite_append" intentionally re-emits.
        # STR2-2 (ImageSpan rewrite guard) stays in _commit_to_log_inline since commit_paragraph
        # has no access to the span list.
        # EOPD-2: a bare shortcode normalises to "" and would match any other shortcode.
        if kind in ("prose", "inline") and self._log_plains and _is_dedup_candidate(plain):
            _last = self._log_plains[-1]
            _norm_last = _ring_norm(_last)
            _norm_incoming = _ring_norm(plain)
            if ((_norm_last != _last or _norm_incoming != plain) and _norm_last == _norm_incoming):
                if len(plain) > len(_last):
                    if kind == "prose":
                        self._apply_write_to_log(len(self._log_plains) - 1, rich_text)
                    elif kind == "inline" and hasattr(self._prose_log, "_rewrite_text_at"):
                        # M-ST-6: rewrite longer inline variant in-place (preserves ImageSpans).
                        self._prose_log._rewrite_text_at(
                            len(self._log_plains) - 1, rich_text, plain
                        )
                _log.debug(
                    "ISPD-1 (commit_paragraph): trailing-emoji dup; len_last=%d len_new=%d",
                    len(_last), len(plain),
                )
                return False
        # Guard: SCP-2 (_guard_cumulative_prefix) pre-populates the ring on every
        # pass-through call so bypass paths are also covered. When SCP-2 routed THIS
        # commit, it sets _scp2_passthrough_norm so we skip the redundant ring check
        # (otherwise SCP-2's own entry would self-reject the commit it just approved).
        _scp2_seeded_norm = getattr(self, "_scp2_passthrough_norm", None)
        _scp2_seeded = _scp2_seeded_norm is not None and _scp2_seeded_norm == _norm
        self._scp2_passthrough_norm = None
        # D-1 (I-2): ring check FIRST — must precede EOPD-3 ratchet so a paragraph
        # that is both a prefix-extension AND in the ring is always rejected.
        # H-SR-3: ring now covers both prose and inline kinds (concept I-2).
        if (not skip_ring
                and kind in ("prose", "inline")
                and _is_dedup_candidate(plain)
                and _norm in self._dup_body_ring
                and not _scp2_seeded):
            return False
        # D-3/EOPD-3: prefix-extension ratchet. If `plain` extends the most-recently
        # committed prose/inline line, rewrite that entry in place rather than appending
        # a duplicate. Extended from kind=="prose" to kind in ("prose","inline") per D-3.
        # H-SR-1: skip EOPD-3 ratchet for inline-with-write_fn — the ratchet would drop
        # the write_fn data (ImageSpans). Inline prefix-extension dedup belongs in
        # write_inline (Sub-fix C) which handles it without losing spans.
        if (kind == "prose" or (kind == "inline" and write_fn is None)) and self._log_plains:
            from hermes_cli.tui.inline_prose import ImageSpan  # noqa: PLC0415  # lazy: inline_prose doesn't import response_flow; no circular risk; cached after first call
            prev_plain = self._log_plains[-1]
            prev_has_image = any(
                isinstance(s, ImageSpan)
                for s in getattr(self._log_texts[-1], "_spans", [])
                # Note: Text._spans stores actual span objects (including ImageSpan) embedded by write_inline.
                # This mirrors the existing pattern at response_flow.py:1073-1074.
            )
            if (
                prev_plain
                and self._last_prose_idx is not None  # None until first prose commit; avoids TypeError
                and self._last_prose_idx == len(self._log_plains) - 1  # tail IS last prose
                and _is_dedup_candidate(prev_plain)
                and not prev_has_image  # STR2-2: never rewrite ImageSpan entries
                and plain != prev_plain
                and plain.startswith(prev_plain)
            ):
                self._apply_write_to_log(len(self._log_plains) - 1, rich_text)
                self._last_prose_idx = len(self._log_plains) - 1  # invariant: equals guard value; explicit contract doc
                return True
            elif (
                kind == "prose"
                and self._last_prose_idx is not None
                and self._last_prose_idx < len(self._log_plains) - 1
                and _is_dedup_candidate(self._log_plains[self._last_prose_idx])
                and plain != self._log_plains[self._last_prose_idx]
                and plain.startswith(self._log_plains[self._last_prose_idx])
                and all(
                    bool(getattr(self._prose_log, "_inline_lines", {}).get(r))
                    for r in range(self._last_prose_idx + 1, len(self._log_plains))
                )
            ):
                # EOPD3-IT Path B: prose at _last_prose_idx, image tail after it.
                # Rewrite prose row in-place; _inline_lines image entries are not touched.
                _log.debug(
                    "EOPD3-IT Path B: rewriting prose at %d, %d image-tail rows preserved",
                    self._last_prose_idx,
                    len(self._log_plains) - 1 - self._last_prose_idx,
                )
                self._rewrite_prose_at_index(self._last_prose_idx, plain)
                return True
        if write_fn is not None:
            # H-ST-3: write_fn must return True on successful append; any falsy value
            # (False, None) is treated as dedup/skip and the index is not advanced.
            result = write_fn(rich_text, plain)
            if not result:
                return False
        else:
            self._prose_log.write_with_source(rich_text, plain)
        self._log_texts.append(rich_text)
        self._log_plains.append(plain)
        self._logical_index += 1
        if plain.strip():
            if kind in ("prose", "inline"):
                # D-3: track last prose/inline idx for EOPD-3 ratchet (both kinds).
                self._last_prose_idx = self._logical_index - 1
            # H-SR-3: ring now covers prose and inline kinds (was prose-only).
            if not skip_ring and kind in ("prose", "inline") and _is_dedup_candidate(plain):
                self._ring_add(_norm)
        return True

    # EOPD-1: backwards-compat alias; keeps existing call sites in tests etc.
    # Must NOT be decorated (decorator changes identity; ILSTREAM-1 gate checks by name).
    # L-ST4-1: DEPRECATED alias kept for test imports only; production code calls commit_paragraph.
    _commit_with_ring = commit_paragraph

    def _ring_add(self, norm: str) -> None:
        """D-4: Add norm to ring, evicting oldest entry if at capacity (FIFO)."""
        if norm in self._dup_body_ring:
            del self._dup_body_ring[norm]  # re-insert at tail (LRU-style refresh)
        elif len(self._dup_body_ring) >= self._dup_body_ring_maxlen:
            # FIFO eviction: remove oldest (first key in insertion order)
            del self._dup_body_ring[next(iter(self._dup_body_ring))]
        self._dup_body_ring[norm] = None  # il-stream-2-exempt: _ring_add is the approved ring mutation helper

    def _ring_rewrite(self, old_norm: str, new_norm: str) -> None:
        """D-4: Replace old_norm in ring with new_norm, preserving FIFO position."""
        if old_norm in self._dup_body_ring:
            # Preserve insertion-order position by rebuilding with key substitution.
            self._dup_body_ring = {
                (new_norm if k == old_norm else k): None
                for k in self._dup_body_ring
            }
        else:
            self._ring_add(new_norm)

    def _rewrite_prose_at_index(self, idx: int, new_plain: str) -> None:
        """EOPD3-IT Path B: rewrite prose entry at idx in ring + parallel arrays.

        Preserves _inline_lines entries beyond idx (STR2-2). Uses _ring_rewrite
        (not _replay_log_no_inline) so only one ring slot changes.
        """
        old_plain = self._log_plains[idx]
        old_norm = _ring_norm(old_plain)
        new_norm = _ring_norm(new_plain)
        self._ring_rewrite(old_norm, new_norm)
        self._log_plains[idx] = new_plain  # il-stream-2-exempt: EOPD3-IT Path B prose row rewrite
        from rich.text import Text as _Text
        self._log_texts[idx] = _Text(new_plain)  # il-stream-2-exempt: EOPD3-IT Path B prose row rewrite
        self._assert_log_invariant("_rewrite_prose_at_index")

    def _reset_log_state(self) -> None:
        """Reset R-B1 parallel tracking. Call when _prose_log is replaced.

        Clears only log-relative state — the row arrays and indices that index
        INTO the old log. Engine/turn-relative state (dedup ring, emitted-media
        set, SCP-2 baseline) is preserved because the same model output stream
        continues across prose-log switches; clearing those would let a model
        retransmit after a section boundary bypass CSDP-2 (manifest as
        whole-block prose duplication). The ring is initialised empty in
        _init_fields, so per-turn freshness is guaranteed by engine lifetime.
        """
        self._logical_index = 0
        self._log_texts.clear()
        self._log_plains.clear()
        self._hr_logical_indices.clear()
        self._footnote_divider_indices.clear()
        self._last_prose_idx = None
        self._section_rule_pending_blank = False
        self._injecting_section_blank = False

    def _do_commit(self, rich_text: "Text", plain: str) -> None:
        """Primary write path shared by _commit_to_log and SECT-2 blank injection.

        Splitting this out eliminates the self-recursion that _commit_to_log
        previously used for SECT-2 blank injection. Callers that need to
        bypass SECT-2 blank consumption call _do_commit directly; _commit_to_log
        is the canonical entry point for ordinary prose commits.
        """
        # D-2 (I-1): ISPD-2 at chokepoint — exact-equal adjacent dedup before ISPD-1.
        # Catches _do_commit callers (blank injection, emoji path) that bypass the wrappers.
        if self._log_plains and plain.strip() and self._log_plains[-1] == plain:
            _log.debug("ISPD-2 (_do_commit): exact-equal adjacent prose dup; dropping %r", plain[:40])
            return

        # ISPD-1: moved to commit_paragraph (M-ST-1 — single chokepoint).

        # STR5-2: single chokepoint for write + ring populate + check.
        self.commit_paragraph(rich_text, plain, kind="prose")  # il-stream-2-exempt: chokepoint call site required by ILSTREAM-2 gate
        self._assert_log_invariant("_commit_to_log")
        # SECT-2: arm the flag when the just-committed line is a section rule.
        if _SECTION_RULE_RE.match(plain.rstrip()):
            self._section_rule_pending_blank = True

    def _commit_to_log(self, rich_text: "Text", plain: str) -> None:
        """R-B1 primary commit: write to prose log AND record in parallel tracking.

        Use for every primary prose-line commit (one per \\n-delimited chunk).
        Increments _logical_index in lock-step with the write so late-arriving
        callbacks can capture committed_idx = _logical_index - 1.
        """
        # SECT-2: consume pending blank flag set by a prior section-rule commit.
        # STR-8: consume only if injected blank actually appended a line;
        # dedup may eat the blank, so we must check len(_log_plains) before/after.
        if (self._section_rule_pending_blank
                and plain.strip()
                and self._logical_index > 0):
            old_len = len(self._log_plains)
            self._do_commit(Text(""), "")
            if len(self._log_plains) > old_len:
                self._section_rule_pending_blank = False
            # else: blank was deduped — keep flag armed for next real commit
        elif self._section_rule_pending_blank and not plain.strip():
            # source-supplied blank already satisfies separator; consume flag without injecting
            self._section_rule_pending_blank = False

        # D-2 (I-1): ISPD-2 now lives in commit_paragraph (the chokepoint). Removed here.
        # ISPD-1: moved to commit_paragraph (M-ST-1 — single chokepoint). Removed here.

        # STR5-2: single chokepoint for write + ring populate + check.
        self.commit_paragraph(rich_text, plain, kind="prose")  # il-stream-2-exempt: chokepoint call site required by ILSTREAM-2 gate
        self._assert_log_invariant("_commit_to_log")
        # SECT-2: arm the flag when the just-committed line is a section rule.
        if _SECTION_RULE_RE.match(plain.rstrip()):
            self._section_rule_pending_blank = True

    def _commit_to_log_inline(
        self,
        spans: "list[object]",
        rich_text: "Text",
        plain: str,
    ) -> None:
        """Variant of _commit_to_log for inline-image lines.

        Preserves ImageSpan objects via write_inline instead of write_with_source.
        ISPD-1 dedup is handled by commit_paragraph (the I-1 chokepoint).
        MUST NOT call _commit_to_log (would lose ImageSpans).
        """
        # D-2 (I-1): ISPD-2 now lives in commit_paragraph (the chokepoint). Removed here.
        # ISPD-1: moved to commit_paragraph (M-ST-1 — single chokepoint). Removed here.
        # STR5-2: single chokepoint for write + ring populate + check.
        # write_fn lambda closes over spans so write_inline's signature is unchanged.
        self.commit_paragraph(  # il-stream-2-exempt: chokepoint call site required by ILSTREAM-2 gate
            rich_text, plain, kind="inline",
            write_fn=lambda _rt, _p: self._prose_log.write_inline(spans),
        )
        self._assert_log_invariant("_commit_to_log_inline")

    def _replay_log_no_inline(self) -> None:
        """Clear+replay every committed entry through write_with_source.

        PRECONDITION: caller has verified _prose_log._inline_lines is empty.
        Used by _apply_write_to_log (tail and full-rewrite no-inline branches)
        and by reflow_hrs_for_width. Single I-1 chokepoint for clear+replay.
        """
        self._prose_log.clear()
        for t, p in zip(self._log_texts, self._log_plains):
            self._prose_log.write_with_source(t, p)

    def reflow_hrs_for_width(self, new_width: int) -> None:
        """Re-derive every tracked HR at *new_width* and replay the log.

        CHR-1 / FDR-3. HR pass is a no-op when no tracked HRs or when the
        prose log has inline-image lines. Footnote-divider pass (FDR-2) always
        runs when new_width > 0 regardless of whether any HRs exist. FM-5
        respected: does NOT call _do_reflow; uses clear+replay (I-1 chokepoint).
        """
        if new_width <= 0:
            return
        # --- HR pass (CHR-1) ---
        if (
            self._hr_logical_indices
            and not getattr(self._prose_log, "_inline_lines", None)
        ):
            # Filter stale indices: array shrinkage between resize ticks or
            # _apply_write_to_log rewrites that escaped the step-2b discard.
            live_indices = {
                i for i in self._hr_logical_indices
                if i < len(self._log_plains) and self._log_plains[i] == "---"
            }
            self._hr_logical_indices = live_indices
            if live_indices:
                # Re-derive via the same chokepoint _emit_rule uses, so the
                # `app.size.width - 6` cap in _make_rule is honoured.
                rule = _make_rule(self._prose_log)
                target_w = getattr(rule, "cell_len", None)
                if target_w is None:
                    target_w = len(getattr(rule, "plain", str(rule)))
                sample_idx = next(iter(live_indices))
                sample_text = self._log_texts[sample_idx]
                current_w = getattr(sample_text, "cell_len", None)
                if current_w is None:
                    current_w = len(getattr(sample_text, "plain", str(sample_text)))
                if current_w != target_w:
                    for idx in live_indices:
                        # CHR-1 resize-time rewrite; parallel arrays stay in sync.
                        self._log_texts[idx] = rule  # il-stream-2-exempt: CHR-1 resize-time HR rewrite
                    # H-DUP-1: reset the SCP-2 tracker before replay so stale
                    # cumulative-prefix state doesn't cause backward-slide drops
                    # or forward-extension re-emits during replay.
                    self._guard_last_plain = None
                    self._guard_tracking = False
                    self._scp_in_replay = True
                    try:
                        self._replay_log_no_inline()
                    finally:
                        self._scp_in_replay = False
        # --- Footnote-divider pass (FDR-2/FDR-3) — always runs ---
        self._reflow_footnote_dividers_for_width(new_width)
        self._assert_log_invariant("reflow_hrs_for_width")

    def _reflow_footnote_dividers_for_width(self, new_width: int) -> None:
        """FDR-2: re-derive footnote-section dividers at *new_width*.

        Uses full new_width (scrollable_content_region.width from on_resize),
        no additional cap — footnote dividers are not inside a CopyableBlock.
        Contrast: committed HRs call _make_rule which applies app.size.width-6.
        """
        if not self._footnote_divider_indices or new_width <= 0:
            return
        if getattr(self._prose_log, "_inline_lines", None):
            return
        # Prune stale indices (turn boundary or log shrinkage).
        live_indices = {
            i for i in self._footnote_divider_indices
            if i < len(self._log_plains)
        }
        self._footnote_divider_indices = live_indices
        if not live_indices:
            return
        new_sep = Text("─" * new_width, style="dim")
        for idx in live_indices:
            self._log_texts[idx] = new_sep  # il-stream-2-exempt: FDR-2 resize-time footnote divider rewrite
            self._log_plains[idx] = "─" * new_width
        self._replay_log_no_inline()
        self._assert_log_invariant("_reflow_footnote_dividers_for_width")

    def _apply_write_to_log(self, logical_index: int, new_text: "Text") -> None:
        """R-B1 idempotency helper for late-arriving writes.

        If logical_index is in range, replace the entry in _log_texts/_log_plains
        and rewrite the prose log via clear+rewrite (Textual's RichLog.write
        renders Text into Strip segments, so mutating _log_texts[i] in place is
        not visible — only clear+rewrite updates the displayed content).

        CONSTRAINT: This method replays all entries via write_with_source. Lines
        originally written via write_inline (ImageSpan lines) will lose their
        inline images on rewrite. Callers MUST NOT route inline-image lines
        through this method. See response_flow.py:1698-1701 for the audit rationale.
        """
        if logical_index < len(self._log_texts):
            # STR4-3: refresh _dup_body_ring entry so the post-rewrite normalised
            # plain replaces the pre-rewrite one. Otherwise CSDP-2 silently blocks
            # future re-emissions of the OLD plain that no longer exists in the log.
            old_plain = self._log_plains[logical_index]
            new_plain = new_text.plain
            # D-4 (STR4-3): use _ring_rewrite so old_norm's FIFO position is preserved.
            # D-5 (I-3): assert removed; dict-ring enforces maxlen in _ring_add.
            if _is_dedup_candidate(old_plain):
                old_norm = _ring_norm(old_plain)
                if _is_dedup_candidate(new_plain):
                    self._ring_rewrite(old_norm, _ring_norm(new_plain))  # il-stream-1-exempt: STR4-3 ring refresh on rewrite
                else:
                    self._dup_body_ring.pop(old_norm, None)  # il-stream-1-exempt: STR4-3 ring refresh on rewrite
            elif _is_dedup_candidate(new_plain):
                self._ring_add(_ring_norm(new_plain))  # il-stream-2-exempt: STR4-3 ring refresh on rewrite
            self._log_texts[logical_index] = new_text
            self._log_plains[logical_index] = new_plain
            # CHR-1: discard the index from HR tracking if the rewrite produced
            # a non-HR plain. Belt-and-braces; rare in practice but cheap.
            if new_plain != "---":
                self._hr_logical_indices.discard(logical_index)
            # STR5-6: if user has scrolled up, emit as new line instead of rewriting in place
            # to avoid scrolling them back to the tail on each emoji-suffix decoration update.
            _scroll_y = getattr(getattr(self._prose_log, "scroll_offset", None), "y", None)
            _max_y = getattr(self._prose_log, "max_scroll_y", None)
            _scrolled_up = (
                _scroll_y is not None
                and _max_y is not None
                and _scroll_y < _max_y
            )
            if _scrolled_up:
                # M-SR-1: route through I-1 chokepoint (rewrite_append) so all
                # visual writes share the single write site. Does NOT advance
                # _logical_index or re-append to log arrays.
                self.commit_paragraph(new_text, new_plain, kind="rewrite_append", skip_ring=True)
                self._assert_log_invariant("_apply_write_to_log")
                return
            if logical_index >= len(self._log_texts) - 32:
                # STR2-7: tail-window partial rewrite — O(1) for NEP/ISPD/emoji-suffix
                # updates which only ever touch _last_prose_idx (the tail).
                # Earlier entries are already scrolled off screen; no clear needed.
                # H-SR-2: if any inline-image line exists in the tail window,
                # use single-entry in-place patch to avoid destroying ImageSpans.
                has_inline_anywhere = bool(getattr(self._prose_log, "_inline_lines", {}))
                if has_inline_anywhere:
                    if hasattr(self._prose_log, "_rewrite_text_at"):
                        self._prose_log._rewrite_text_at(logical_index, new_text, new_plain)
                    else:
                        # Fallback for plain CopyableRichLog (no inline support)
                        self._prose_log.write_with_source(new_text, new_plain)
                else:
                    # H-ST-1: replay ALL entries (not just tail) to preserve I-3 invariant.
                    # Tail-only replay left the rendered widget with fewer lines than
                    # _log_texts, breaking parallel tracking on subsequent scroll/reflow.
                    self._replay_log_no_inline()
            else:
                # Full-rewrite path for deep rewrites (rare; none today).
                # H-SR-2: check for inline lines in the full window too.
                has_inline_in_full = bool(getattr(self._prose_log, "_inline_lines", {}))
                if has_inline_in_full:
                    if hasattr(self._prose_log, "_rewrite_text_at"):
                        self._prose_log._rewrite_text_at(logical_index, new_text, new_plain)
                    else:
                        self._prose_log.write_with_source(new_text, new_plain)
                else:
                    self._replay_log_no_inline()
            # D-5 (I-3): overflow enforced by _ring_add; assert removed (stripped by -O).
            self._assert_log_invariant("_apply_write_to_log")
        else:
            if len(self._log_texts) == 0:
                _log.debug(
                    "Late write for logical_index=%d dropped (log cleared)",
                    logical_index,
                )
            else:
                _log.warning(
                    "Late write for logical_index=%d out of range (log size=%d); "
                    "possible bug: _logical_index not incremented at all commit sites",
                    logical_index,
                    len(self._log_texts),
                )

    def _guard_cumulative_prefix(self, plain: str) -> Optional[str]:
        """SCP-2 defensive guard. Returns text to commit (possibly stripped), or None to drop.

        Tracking-mode state machine: only collapses after an actual prefix extension
        is observed in this turn, to avoid false positives on independent lines.

        Invariant: _guard_last_plain holds the FULL cumulative string (not the emitted delta).
        """
        # H-DUP-1: during replay the log content is already correct; pass through verbatim
        # without updating _guard_last_plain or _guard_tracking so the live-stream baseline
        # is not corrupted by the replay re-entries.
        if self._scp_in_replay:
            return plain  # verbatim replay: no extension/shrink accounting, no tracker write

        last = self._guard_last_plain

        if last is None:
            self._guard_last_plain = plain
            if _is_dedup_candidate(plain):
                _scp2_norm = _ring_norm(plain)
                # il-stream-2-exempt: SCP-2 prose-path ring entry; _guard_cumulative_prefix is an approved bypass
                self._ring_add(_scp2_norm)  # il-stream-1-exempt: SCP-2 prose-path ring entry (called before _commit_with_ring)
                self._scp2_passthrough_norm = _scp2_norm
            return plain  # first commit this turn; pass through and arm baseline

        if plain.startswith(last) and len(plain) > len(last):
            # FM-7: forward extension → enter tracking mode and return FULL plain
            # (not tail). The EOPD-3 ratchet at commit_paragraph:1068-1088 needs
            # plain.startswith(prev_plain) to fire; passing the tail would orphan
            # it as a new row. _apply_write_to_log:1304 calls _ring_rewrite to
            # rotate the ring entry from the prior plain's norm to the new norm,
            # so no SCP-2 ring prime / _scp2_passthrough_norm seed is needed here.
            _log.debug(
                "SCP-2: cumulative extension; prior_len=%d full_len=%d",
                len(last), len(plain),
            )
            self._guard_tracking = True
            self._guard_last_plain = plain   # track full cumulative string
            return plain

        if plain == last:
            if self._guard_tracking:
                _log.debug("SCP-2: dropping idempotent re-emit; len=%d", len(plain))
                return None
            # CSDP-2: also drop if this long body was recently committed (cross-section dup).
            _norm = _ring_norm(plain)
            if _is_dedup_candidate(plain) and _norm in self._dup_body_ring:
                _log.debug("CSDP-2: cross-section dup drop; len=%d", len(plain))
                return None
            self._guard_last_plain = plain  # raw: used for exact-match fast-path (plain == last);
                                            # normalising would merge distinct trailing-emoji variants
            if _is_dedup_candidate(plain):
                # il-stream-2-exempt: SCP-2 prose-path ring entry; _guard_cumulative_prefix is an approved bypass
                self._ring_add(_norm)  # il-stream-1-exempt: SCP-2 prose-path ring entry
                self._scp2_passthrough_norm = _norm
            return plain  # not tracking → independent repeat (e.g. repeated "---" separator);
                          # pass through unconditionally. This is intentional: suppressing exact
                          # repeats when not tracking would cause false-positive drops on lines
                          # like horizontal rules that legitimately recur.

        if last.startswith(plain) and len(plain) < len(last) and self._guard_tracking:
            # Backward slide while tracking → artifact, drop.
            # Do NOT update _guard_last_plain here: the baseline must remain at the
            # prior committed full-length string so subsequent forward extensions are
            # computed correctly.
            _log.debug(
                "SCP-2: dropping backward-prefix slide; committed_len=%d incoming_len=%d",
                len(last), len(plain),
            )
            return None

        # Non-prefix line: exit tracking mode, reset baseline.
        self._guard_tracking = False
        # CSDP-2: check ring before committing this new body.
        _norm = _ring_norm(plain)
        if _is_dedup_candidate(plain) and _norm in self._dup_body_ring:
            _log.debug("CSDP-2: cross-section non-prefix dup drop; len=%d", len(plain))
            return None
        self._guard_last_plain = plain
        if _is_dedup_candidate(plain):
            # il-stream-2-exempt: SCP-2 prose-path ring entry; _guard_cumulative_prefix is an approved bypass
            self._ring_add(_norm)  # il-stream-1-exempt: SCP-2 prose-path ring entry
            self._scp2_passthrough_norm = _norm
        return plain

    def _write_prose(self, rich_text: "Text", plain: str) -> None:
        """Write a prose line and optionally fire the prose callback."""
        plain, rich_text = _strip_stray_role_glyph_prefix(plain, rich_text)
        # FM-7: SCP-2 no longer shrinks `plain` to a tail on forward-extension.
        # The full extended string flows into commit_paragraph; the EOPD-3
        # ratchet collapses it against the prior committed entry in place.
        if self._guard_cumulative_prefix(plain) is None:
            return
        # Bug-1 debug: detect repeated lines emitted in the same turn.
        if plain.strip():
            prev = getattr(self, "_last_prose_plain", None)
            if prev == plain.strip():
                _log.debug("_write_prose: DOUBLE-EMIT detected plain=%r", plain)
            self._last_prose_plain = plain.strip()
        _log.debug("_write_prose: plain=%r", plain[:120] if len(plain) > 120 else plain)
        self._dup_trace("prose_main", plain)
        self._commit_to_log(rich_text, plain)
        # STR4-1: _last_prose_idx is now updated by _commit_with_ring inside
        # _commit_to_log; the separate set here was a double-write. Removed.
        if self._prose_callback is not None and plain.strip():
            try:
                self._prose_callback(plain)
            except Exception:
                _log.exception("prose callback failed in _write_prose")

    def _sync_prose_log(self) -> None:
        """Refresh the active prose destination from the owning message panel.

        R-B1: when the prose-log instance changes, reset parallel tracking.
        Pending late-arriving callbacks for the previous log capture a stale
        index (>= len(_log_texts) == 0 after reset) and are dropped silently
        in _apply_write_to_log — correct.
        """
        getter = getattr(type(self._panel), "current_prose_log", None)
        new_log = (
            self._panel.current_prose_log()
            if callable(getter)
            else self._panel.response_log
        )
        if self._tracked_prose_log is not None and new_log is not self._tracked_prose_log:
            # CHR-1/FDR-3: snapshot reflow data to old log before clearing engine
            # state, so the old prose section can self-reflow on future resizes even
            # after _response_engine is cleared (section switch, not widget unmount).
            _prev = self._tracked_prose_log
            if (self._hr_logical_indices or self._footnote_divider_indices) and not getattr(_prev, "_inline_lines", None):
                _prev._frozen_reflow = _FrozenReflowState(  # type: ignore[attr-defined]
                    self._log_texts,
                    self._log_plains,
                    self._hr_logical_indices,
                    self._footnote_divider_indices,
                )
            # _reset_log_state preserves engine/turn-relative state (ring, media,
            # SCP-2 baseline) by design — see its docstring.
            self._reset_log_state()
        # H-SR-4: arm the streaming guard on first assignment so mid-turn resize does
        # not race the chokepoint (FM-5). set_streaming(True) defers _do_reflow while
        # content is arriving; flush() calls set_streaming(False) on turn end.
        _is_new_log = new_log is not self._tracked_prose_log
        # CHR-1: clear backref on the previous log before pointing it elsewhere.
        if _is_new_log and self._tracked_prose_log is not None:
            if getattr(self._tracked_prose_log, "_response_engine", None) is self:
                self._tracked_prose_log._response_engine = None
        self._tracked_prose_log = new_log
        self._prose_log = new_log
        if _is_new_log:
            # CHR-1: arm backref so InlineProseLog.on_resize can call into the engine.
            new_log._response_engine = self
            if hasattr(new_log, "set_streaming"):
                new_log.set_streaming(True)

    def _flush_pending_heading(self) -> None:
        """Write any stashed heading when the next write is not a rule."""
        if self._pending_heading is not None:
            rt, plain = self._pending_heading
            self._pending_heading = None
            self._sync_prose_log()
            plain, rt = _substitute_unicode_shortcodes(plain, rt, self._emoji_registry)
            self._write_prose(rt, plain)

    def _stash_or_commit_prose(
        self,
        block_result: str,
        inline_ansi: str,
        rich_text: "Text",
        plain: str,
    ) -> None:
        """Stash if block_result is an ATX heading; otherwise flush+commit."""
        if _MD_HEADING_RE.match(block_result):
            self._flush_pending_heading()
            self._pending_heading = (rich_text, plain)
        else:
            self._flush_pending_heading()
            self._commit_prose_line(inline_ansi, plain)

    def _style_prose_line(self, line: str) -> str:
        """Return *line* styled by the markdown pipeline, or unchanged when off.

        ``app._markdown_enabled`` is set by the /markdown command and read per
        line so a toggle applies to the next line.
        """
        from agent.rich_output import apply_block_line, apply_inline_markdown
        app = getattr(self._panel, "app", None)
        if getattr(app, "_markdown_enabled", True) is False:
            return line
        return apply_inline_markdown(apply_block_line(line, width=self._get_prose_width()))

    def _get_prose_width(self) -> int:
        """Return current prose log column width for pre-wrap calculations.  # il-glyph-exempt: pre-DSR literal

        STR2-7: delegates to the module-level _resolve_log_width() cascade
        (scrollable_content_region → size → app.size − 6) so fallback logic is
        consistent with _make_rule(). The bare except is il-ex-1-exempt because
        widget geometry is unavailable before layout; the fallback is a safe default.
        """
        log = getattr(self._prose_log, "_log", self._prose_log)  # unwrap _DimRichLogProxy
        try:
            w = _resolve_log_width(log)
            if w > 0:
                return w
        except Exception:  # il-ex-1-exempt: pre-layout; geometry unavailable
            pass
        return _LIST_WRAP_WIDTH

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def feed(self, chunk: str) -> None:
        """Update partial preview for the in-progress line.  # il-glyph-exempt: pre-DSR literal

        Called from _consume_output() on every chunk.  Does NOT process
        complete lines — that remains _commit_lines() → process_line().
        Manages _partial so flush() can drain it at end-of-turn.
        """
        if self._detached:
            self._reset_fence_state()
            self._partial = ""  # STR2-3: clear on detach as on exception
            return
        if "\n" in chunk:
            self._clear_partial_preview()
            self._partial = chunk.rsplit("\n", 1)[1]
        else:
            self._partial += chunk
            if len(self._partial) > 65536:
                _log.warning("[STREAM-BUF] partial overflow; dropping oldest %d bytes",
                             len(self._partial) - 65536)
                self._partial = self._partial[-65536:]
        if self._partial:
            clean = _ORPHANED_CSI_RE.sub("", self._partial)
            if clean != self._partial:
                _log.debug(
                    "[STREAM-BUF] orphan-CSI suppressed: len=%d → %d",  # il-glyph-exempt: pre-DSR literal
                    len(self._partial), len(clean),
                )
            if clean:
                self._route_partial(clean)

    def _route_partial(self, fragment: str) -> None:
        if self._state not in ("IN_CODE", "IN_INDENTED_CODE"):
            return
        block = self._active_block
        if block is None or not getattr(block, "is_mounted", True):
            return
        try:
            block.feed_partial(fragment)
        except Exception:
            _log.exception("_route_partial: feed_partial raised (block likely unmounted); clearing")
            self._reset_fence_state()
            self._active_block = None
            self._state = "NORMAL"  # STR-11: prevent stale state visible to _clear_partial_preview
            self._partial = ""  # STR2-16: discard stale partial so next feed doesn't replay it

    def _clear_partial_preview(self) -> None:
        if self._state in ("IN_CODE", "IN_INDENTED_CODE"):
            if self._active_block is not None:
                self._active_block.clear_partial()
        self._partial = ""

    # ------------------------------------------------------------------
    # process_line helpers
    # ------------------------------------------------------------------

    def _handle_footnote(self, raw: str) -> bool:
        """Collect or continue a footnote definition. Returns True if consumed."""
        fn = self._clf.is_footnote_def(raw)
        if fn is not None:
            label, body = fn
            if label not in self._footnote_defs:
                if len(self._footnote_defs) >= _MAX_FOOTNOTES:
                    _log.warning(
                        "footnote buffer cap (%d entries) reached; dropping new entry %r",
                        _MAX_FOOTNOTES, label,
                    )
                    self._footnote_def_open = None  # critical: continuations no longer routed
                    return True
                self._footnote_order.append(label)
            self._footnote_defs[label] = body
            self._footnote_def_open = label
            return True
        if self._clf.is_footnote_continuation(raw, self._footnote_def_open is not None):
            self._footnote_defs[self._footnote_def_open] += " " + raw.strip()
            return True
        self._footnote_def_open = None
        return False

    def _collect_cite(self, n: int, title: str, url: str) -> None:
        """Add a parsed citation entry to the collection."""
        if n not in self._cite_entries and len(self._cite_entries) >= _MAX_CITATIONS:
            _log.warning(
                "citation buffer cap (%d entries) reached; dropping citation %d",
                _MAX_CITATIONS, n,
            )
            self._dropped_citation_count += 1
            return
        self._cite_entries[n] = (title, url)
        if n not in self._cite_order:
            self._cite_order.append(n)

    def _render_cite_dim(self, text: str) -> None:
        """Render an unparseable CITE block as dim prose so it doesn't vanish silently."""
        from rich.text import Text as RichText
        self._flush_pending_heading()
        self._sync_prose_log()
        plain = text
        rt = RichText(text, style="dim")
        plain, rt = _substitute_unicode_shortcodes(plain, rt, self._emoji_registry)
        self._write_prose(rt, plain)

    def _drain_cite_partial(self) -> None:
        """Flush any buffered partial CITE block (e.g. at turn end) as dim text."""
        if self._cite_partial_buf is not None:
            self._render_cite_dim(" ".join(self._cite_partial_buf))
            self._cite_partial_buf = None

    def _handle_citation_line(self, raw: str) -> bool:
        """Collect a citation tag line. Returns True if consumed.

        Handles multi-line CITE blocks: when the model puts the URL on the next
        line we buffer up to 3 lines before giving up and rendering dim.
        """
        stripped = raw.strip()

        # --- continue a buffered multi-line CITE block ---
        if self._cite_partial_buf is not None:
            if not stripped:
                # Blank line terminates the partial block — drain as dim, let blank flow through
                self._drain_cite_partial()
                return False
            self._cite_partial_buf.append(stripped)
            combined = " ".join(self._cite_partial_buf)
            if stripped.endswith("]"):
                self._cite_partial_buf = None
                cite = self._clf.is_citation(combined)
                if cite is not None:
                    self._collect_cite(*cite)
                else:
                    self._render_cite_dim(combined)
                return True
            if len(self._cite_partial_buf) >= 3:
                # Give up buffering; render what we have as dim
                self._drain_cite_partial()
            return True

        # --- single-line fast path ---
        cite = self._clf.is_citation(raw)
        if cite is not None:
            self._collect_cite(*cite)
            return True

        # --- start of a multi-line CITE block ---
        if _CITE_OPEN_RE.match(stripped) and not stripped.endswith("]"):
            self._cite_partial_buf = [stripped]
            return True

        # --- complete but unparseable CITE line (e.g. missing URL) ---
        if stripped.startswith("[CITE:") and stripped.endswith("]"):
            self._render_cite_dim(stripped)
            return True

        return False

    def _dispatch_normal_state(self, raw: str, intro_candidate: bool) -> bool:
        """Handle code-detection paths in NORMAL state.

        Returns True when the line is fully consumed (code block opened/emitted,
        pending source resolved, math opened, etc.).  Returns False when no
        code-detection path matched and prose rendering should proceed.
        """
        from agent.rich_output import apply_block_line, apply_inline_markdown
        stripped = raw.strip()

        was_pending_code_intro = self._pending_code_intro
        if was_pending_code_intro:
            self._pending_code_intro = False
            if (
                stripped
                and self._clf.is_fence_open(raw) is None
                and self._clf.is_indented_code(raw) is None
                and not self._clf.looks_like_source_line(raw)
                and not _LIST_PREFIX_RE.match(raw)
                and not stripped.endswith(":")
            ):
                self._flush_code_fence_buffer()
                self._flush_block_buf()
                self._emit_complete_code_block([raw])
                return True
        # STR2-4: _pending_code_intro is set AFTER all early-return dispatch paths below,
        # so that fence/math/indented-code lines do NOT arm it for the next line.

        # Block math — checked BEFORE fence detection ($$ would match _FENCE_OPEN_RE)
        if self._math_enabled:
            oneline = self._clf.is_block_math_oneline(raw)
            if oneline is not None:
                self._flush_code_fence_buffer()
                self._flush_block_buf()
                self._flush_math_block(oneline)
                return True
            open_with_head = self._clf.block_math_open_with_head(raw)
            if open_with_head is not None:
                self._flush_code_fence_buffer()
                self._flush_block_buf()
                self._flush_pending_heading()  # STR-3: flush stashed heading before math open
                self._math_lines = []
                self._math_delim, head = open_with_head
                self._math_env = stripped
                if head.strip():
                    self._math_lines.append(head)
                self._state = "IN_MATH"
                return True

        fence = self._clf.is_fence_open(raw)
        if fence is not None:
            lang, fchar, fdepth = fence
            self._flush_code_fence_buffer()
            self._flush_block_buf()
            self._flush_pending_heading()  # STR-3: flush stashed heading before fence open
            self._state = "IN_CODE"
            self._fence_opened_at = _time.monotonic()
            _log.debug("[STREAM-FENCE] opened lang=%r", lang)
            self._fence_char = fchar
            self._fence_depth = fdepth
            self._list_cont_indent = ""
            self._active_block = self._open_code_block(lang)
            # D5: fence-open entrance cue — first fence per turn only.
            if self._first_fence_in_turn and self._active_block is not None:
                host = self._active_block
                try:
                    host.add_class("streaming-fence-just-opened")
                    self._panel.set_timer(  # il-timer-exempt: one-shot lambda on panel; lambda guards h.is_mounted
                        0.08,
                        lambda h=host: (
                            h.remove_class("streaming-fence-just-opened")
                            if h.is_mounted else None
                        ),
                    )
                except Exception:
                    _log.debug("D5 fence-open cue failed", exc_info=True)
                self._first_fence_in_turn = False
            return True

        indent_content = self._clf.is_indented_code(raw)
        is_blank_prev = self._prev_raw.strip() == ""
        is_intro_prev = _is_code_intro_label(self._prev_raw)
        if indent_content is not None and (is_blank_prev or is_intro_prev):
            # STR-4: widen gate — blank OR intro label (e.g. "Here is the function:")
            self._flush_code_fence_buffer()
            self._flush_block_buf()
            self._flush_pending_heading()  # STR-3: flush stashed heading before indented-code start
            self._state = "IN_INDENTED_CODE"
            self._list_cont_indent = ""
            self._active_block = self._open_code_block("")
            self._active_block.append_line(indent_content)
            return True

        inline_label = self._clf.is_inline_code_label(raw)
        if inline_label is not None:
            value = inline_label[1].strip()
            if value and not stripped.endswith(":"):
                self._flush_code_fence_buffer()
                self._flush_block_buf()
                label = f"{inline_label[0]}:"
                block_ansi = apply_block_line(label, width=self._get_prose_width())
                inline_ansi = apply_inline_markdown(block_ansi)
                plain = strip_ansi(inline_ansi)
                rich_text = Text.from_ansi(normalize_ansi_for_render(inline_ansi))
                self._flush_pending_heading()
                plain, rich_text = _substitute_unicode_shortcodes(plain, rich_text, self._emoji_registry)
                self._write_prose(rich_text, plain)
                self._emit_complete_code_block([value])
                return True

        # STR2-4: arm _pending_code_intro only when the line exits via the normal-prose
        # path (return False below). All early-return paths above skip this assignment.
        if intro_candidate:
            self._pending_code_intro = True
        return False

    def _handle_unknown_state(self, raw: str) -> bool:
        """Recover from an unknown _state. Logs once and falls through to prose."""
        self._reset_fence_state()  # STR-1: reset fence timer + config unconditionally at entry
        _log.warning(
            "response_flow: unknown _state=%r; resetting to NORMAL", self._state
        )
        if self._active_block is not None:
            try:
                self._active_block.flush()
            except Exception:
                # flush on an orphaned block may fail if the widget was already removed
                _log.debug(
                    "response_flow: _handle_unknown_state: flush on orphaned block failed",
                    exc_info=True,
                )
            finally:
                # STR2-8: ensure _active_block is cleared even when flush() raises,
                # preventing orphan check from failing and block from being leaked.
                self._active_block = None
        self._state = "NORMAL"
        self._active_block = None
        # STR3-6: clear _prev_raw so the current-line IN_INDENTED_CODE blank-line gate
        # in _dispatch_normal_state (which checks _prev_raw == "" to decide if the
        # prior line was blank) sees a clean slate during state recovery. The clear is
        # WITHIN-LINE only — process_line's try/finally re-assigns _prev_raw = raw at
        # function exit, so the next line still sees its actual predecessor.
        self._prev_raw = ""
        # STR5-7: prevent process_line's finally from overwriting the cleared _prev_raw
        self._recovery_happened = True
        return False  # caller falls through to NORMAL classification + prose

    def _dispatch_non_normal_state(self, raw: str) -> bool:
        """Handle a line while in a non-NORMAL state.

        Returns True when the line is fully consumed.
        Returns False for IN_INDENTED_CODE block-close paths —
        caller must fall through to prose rendering for the closing line.
        """
        if self._state == "IN_CODE":
            if self._active_block is None:
                self._state = "NORMAL"
                return False  # re-classify via A-1 path
            if self._clf.is_fence_close(raw, self._fence_char, self._fence_depth):
                _lang = getattr(self._active_block, "_lang", "")
                self._active_block.complete(self._skin_vars)
                self._active_block = None
                self._state = "NORMAL"
                _elapsed_ms = (
                    (_time.monotonic() - self._fence_opened_at) * 1000.0
                    if self._fence_opened_at is not None else -1.0
                )
                _log.debug(
                    "[STREAM-FENCE] closed lang=%r elapsed_ms=%.1f",
                    _lang,
                    _elapsed_ms,
                )
                self._reset_fence_state()
                return True
            self._active_block.append_line(raw)
            return True

        if self._state == "IN_INDENTED_CODE":
            if self._active_block is None:
                self._state = "NORMAL"
                return False
            if raw == "":
                self._active_block.append_line("")
                return True
            indent_m = self._clf.is_indented_code(raw)
            if indent_m is not None:
                self._active_block.append_line(indent_m)
                return True
            self._active_block.complete(self._skin_vars)
            self._active_block = None
            self._state = "NORMAL"
            return False  # fall through to prose for the closing line

        if self._state == "IN_MATH":
            tail = self._clf.block_math_close_with_tail(raw, self._math_delim)
            if tail is not None:
                if tail.strip():
                    self._math_lines.append(tail)
                self._flush_math_block("\n".join(self._math_lines))
                self._math_lines = []
                self._math_env = ""
                self._math_delim = ""
                self._state = "NORMAL"
            else:
                if len(self._math_lines) >= _MAX_MATH_LINES:
                    _log.warning(
                        "math block exceeded %d lines; aborting math state",
                        _MAX_MATH_LINES,
                    )
                    self._state = "NORMAL"
                    self._math_lines.clear()
                    self._math_delim = ""
                    return True
                self._math_lines.append(raw)
            return True

        return self._handle_unknown_state(raw)

    def _dispatch_prose(self, raw: str, intro_candidate: bool) -> None:
        """Render raw as prose through StreamingBlockBuffer + markdown pipeline.

        STR2-9: _dispatch_prose is only called when self._state == "NORMAL" (either
        directly from process_line's NORMAL branch or after a state fall-through in
        _dispatch_non_normal_state).  _apply_inline_math may produce new $ markers
        but does NOT change _state — the math substitution is purely textual.
        """
        # M-ST-8: assert stripped by python -O; use explicit guard so stale state is
        # detected in optimised builds too.
        if self._state != "NORMAL":
            _log.error(
                "_dispatch_prose called with _state=%r; expected NORMAL — dropping line",
                self._state,
            )
            return
        # CITE lines that slipped past _handle_citation_line (e.g. mid-buffer URL lines)
        # are rendered dim so they don't appear as bright unstyled text.
        if raw.strip().startswith("[CITE:"):
            self._flush_block_buf()  # flush any pending blank so it appears before this dim line
            self._render_cite_dim(raw.strip())
            return
        if self._math_enabled:
            raw = self._apply_inline_math(raw)
        block_result = self._block_buf.process_line(raw)
        if block_result is None:
            return  # buffered (setext/table lookahead)
        if _is_horizontal_rule(block_result):
            self._emit_rule()
            return
        list_ci = _detect_list_cont_indent(block_result)
        if list_ci:
            self._list_cont_indent = list_ci
        else:
            stripped = block_result.strip()
            if (stripped == ""
                or _HR_RE.match(stripped)
                or _FENCE_OPEN_RE.match(stripped)
                or _LIST_PREFIX_RE.match(block_result)):
                self._list_cont_indent = ""
            elif self._list_cont_indent and not block_result[0:1].isspace():
                self._list_cont_indent = ""
        inline_ansi = self._style_prose_line(block_result)
        # Pre-wrap after rendering so apply_block_line sees a single-line input.
        # Uses ANSI-aware width measurement and adapts to actual prose log width.
        if list_ci:
            inline_ansi = _apply_cont_indent_ansi(inline_ansi, list_ci, self._get_prose_width())
        self._sync_prose_log()
        plain = strip_ansi(inline_ansi)
        rich_text = Text.from_ansi(normalize_ansi_for_render(inline_ansi))
        if not self._write_prose_inline_emojis(rich_text, plain):
            plain, rich_text = _substitute_unicode_shortcodes(plain, rich_text, self._emoji_registry)
            self._stash_or_commit_prose(block_result, inline_ansi, rich_text, plain)
        else:
            self._flush_code_fence_buffer()
        self._pending_code_intro = intro_candidate or _is_code_intro_label(plain)

    def process_line(self, raw: str) -> None:
        """Process one complete line (no trailing newline)."""
        if self._detached:
            self._partial = ""  # STR2-3: clear on detach as on exception
            return
        # STR5-7: clear recovery flag at entry so only _handle_unknown_state can set it.
        self._recovery_happened = False
        # STR5-11: entry warning for stuck state machines; 5s cooldown to avoid log spam.
        _KNOWN_STATES = ("NORMAL", "IN_CODE", "IN_INDENTED_CODE", "IN_MATH")
        if self._state not in _KNOWN_STATES:
            now_warn = _time.monotonic()
            if now_warn - self._process_line_warn_at >= 5.0:
                _log.warning("process_line entered with unexpected state=%r", self._state)
                self._process_line_warn_at = now_warn
        # _prev_raw must hold the PREVIOUS line's raw when _dispatch_normal_state
        # checks the blank-line gate for IN_INDENTED_CODE. Update it via try/finally
        # so all early-return paths (non-normal dispatch, footnote/citation) also
        # record this line for the next call.
        try:
            if self._state == "NORMAL" and (
                self._mount_media_callback is not None
                or self._inline_media_callback is not None
            ):
                if self._scan_media_urls(raw):
                    return  # MEDIA: image line consumed — suppress from prose
            intro_candidate = _is_code_intro_label(raw)
            if self._state != "NORMAL":
                if self._dispatch_non_normal_state(raw):
                    return
                # State just fell back to NORMAL on a block close. The closing line
                # itself still needs full NORMAL-state classification — see A-1.
            if self._state == "NORMAL":
                if self._handle_footnote(raw) or (
                    self._citations_enabled and self._handle_citation_line(raw)
                ):
                    self._flush_code_fence_buffer()  # drain before footnote footer
                    self._flush_block_buf()  # flush any pending blank line so it appears before the citation
                    return
                if self._dispatch_normal_state(raw, intro_candidate):
                    return
            self._dispatch_prose(raw, intro_candidate)
        finally:
            # STR5-7: skip _prev_raw update when _handle_unknown_state cleared it this line.
            if not self._recovery_happened:
                self._prev_raw = raw

    def _scan_media_urls(self, line: str) -> bool:
        """Scan a NORMAL-state line for media URLs; return True if line was consumed.

        A MEDIA: image line is consumed (suppressed from prose) when
        _inline_media_callback is set — the image is split-mounted inline.
        YouTube/video/audio URLs are never consumed; they remain in prose as text.
        """
        from hermes_cli.tui.media_player import (
            _YOUTUBE_RE, _VIDEO_EXT_RE, _AUDIO_EXT_RE, _inline_media_config,
        )
        # MEDIA: <image-path> emitted in assistant prose (model fallback when the
        # python tool's auto-capture didn't produce one). Strict prefix only —
        # bare paths in prose are too noisy ("see foo.png" would match).
        # il-arc-3-exempt: _MEDIA_EXTRACT_RE/_IMAGE_EXTS shared constants from tool_blocks; no circular dep
        from hermes_cli.tui.tool_blocks._shared import (
            _MEDIA_EXTRACT_RE, _IMAGE_EXTS,
        )
        from pathlib import Path as _Path
        m = _MEDIA_EXTRACT_RE.match(line.strip())
        if m:
            image_path = m.group(1).strip()
            if (
                _Path(image_path).suffix.lower() in _IMAGE_EXTS
                and image_path not in self._emitted_media_urls
            ):
                self._emitted_media_urls.add(image_path)
                if self._inline_media_callback is not None:
                    self._inline_media_callback(image_path)
                    return True  # line consumed — caller skips prose write
                elif self._mount_media_callback:
                    self._mount_media_callback("image", image_path)
                    # fallback: not consumed, line still written to prose
        cfg = _inline_media_config()
        if not cfg.enabled:
            return False
        if cfg.youtube:
            for url in _YOUTUBE_RE.findall(line):
                if url not in self._emitted_media_urls:
                    self._emitted_media_urls.add(url)
                    if self._mount_media_callback:
                        self._mount_media_callback("youtube", url)
        for url in _VIDEO_EXT_RE.findall(line):
            if url not in self._emitted_media_urls:
                self._emitted_media_urls.add(url)
                if self._mount_media_callback:
                    self._mount_media_callback("video", url)
        if cfg.audio:
            for url in _AUDIO_EXT_RE.findall(line):
                if url not in self._emitted_media_urls:
                    self._emitted_media_urls.add(url)
                    if self._mount_media_callback:
                        self._mount_media_callback("audio", url)
        return False

    def _has_image_support(self) -> bool:
        from hermes_cli.tui.kitty_graphics import get_caps, GraphicsCap
        cap = get_caps()
        # Custom emoji are mounted inline inside prose flow. Accept any current
        # image-capable renderer here. Capability preference still comes from
        # kitty_graphics.get_caps(), which already prefers TGP over SIXEL when
        # both are available.
        return cap in (GraphicsCap.TGP, GraphicsCap.SIXEL, GraphicsCap.HALFBLOCK)

    def _extract_emoji_refs(self, text: str) -> "list[str]":
        """Return distinct emoji names found in text that exist in the registry.

        NOTE: Test-only public surface. Production emoji rendering goes through
        `_write_prose_inline_emojis`. Do not call from new production code.
        """
        if (
            self._emoji_registry is None
            or not self._emoji_images_enabled
            or not self._has_image_support()
        ):
            return []
        seen: set[str] = set()
        out: list[str] = []
        for m in _EMOJI_RE.finditer(text):
            name = m.group(1).lower()
            if name not in seen and self._emoji_registry.get(name) is not None:
                seen.add(name)
                out.append(name)
        return out

    def _write_prose_inline_emojis(self, rich_text: "Text", plain: str) -> bool:
        """Write one prose line using InlineProseLog image spans when possible."""
        plain, rich_text = _strip_stray_role_glyph_prefix(plain, rich_text)
        registry = self._emoji_registry
        prose_log = self._prose_log
        if (
            registry is None
            or not self._emoji_images_enabled
            or not self._has_image_support()
            or not hasattr(prose_log, "write_inline")
        ):
            return False

        from hermes_cli.tui.inline_prose import ImageSpan, TextSpan

        # NEP-3: trailing-emoji boundary check — must run before the found_image scan so
        # it fires even when incoming plain has no emoji tokens (bare-text re-emit case).
        # Guard `stripped_prev != prev_plain` ensures this only fires when emoji was actually
        # present in the previous line (avoids false positives on pure-text duplicates).
        _nep3_prev_idx = self._last_prose_idx
        _nep3_prev_plain = self._log_plains[_nep3_prev_idx] if _nep3_prev_idx is not None and _nep3_prev_idx < len(self._log_plains) else ""
        # STR-17: run both normalisers so Unicode trailing glyphs + :shortcode: tokens are caught
        _nep3_stripped = _strip_trailing_emoji_shortcodes(_normalise_trailing_emoji(_nep3_prev_plain))
        if _nep3_prev_idx is not None and _nep3_stripped and _nep3_stripped != _nep3_prev_plain and plain.rstrip() == _nep3_stripped:
            _log.debug("dropping prose dedup: trailing-emoji boundary match plain=%r", plain)
            return True

        # Pre-convert Unicode-only shortcodes (e.g. :alien:, :sick:) so they
        # render as glyphs even when interleaved with image-registered emojis
        # on the same line. Image-claimed names are left as :name: tokens so
        # the ImageSpan loop below can still consume them.
        plain, rich_text = _substitute_unicode_shortcodes(
            plain, rich_text, registry, skip_image_claimed=True,
        )

        spans: list[object] = []
        cursor = 0
        found_image = False
        for match in _EMOJI_RE.finditer(plain):
            name = match.group(1).lower()
            entry = registry.get(name)
            if entry is None:
                continue
            start, end = match.span()
            if start > cursor:
                spans.append(TextSpan(text=rich_text[cursor:start]))
            image_path = Path(entry.path)
            spans.append(
                ImageSpan(
                    image_path=image_path,
                    cell_width=max(1, int(getattr(entry, "cell_width", 2) or 2)),
                    cell_height=max(1, int(getattr(entry, "cell_height", 1) or 1)),
                    alt_text=plain[start:end],
                    cache_key=f"emoji:{name}:{image_path}",
                )
            )
            cursor = end
            found_image = True

        if not found_image:
            return False

        if cursor < len(plain):
            spans.append(TextSpan(text=rich_text[cursor:]))

        # SECT-2: consume pending blank flag before committing this emoji line.
        # The emoji path mutates _log_texts/_log_plains directly and bypasses
        # _commit_to_log, so we mirror its SECT-2 blank injection via _do_commit.
        if (self._section_rule_pending_blank
                and plain.strip()
                and self._logical_index > 0):
            self._section_rule_pending_blank = False
            self._do_commit(Text(""), "")
        elif self._section_rule_pending_blank and not plain.strip():
            self._section_rule_pending_blank = False

        self._flush_pending_heading()

        prev_idx = self._last_prose_idx
        prev_plain = self._log_plains[prev_idx] if prev_idx is not None and prev_idx < len(self._log_plains) else ""
        if prev_idx is not None and prev_plain and plain.startswith(prev_plain):
            # STR-9: short-circuit if plain content is identical (style-only change or
            # no actual change) — avoids full clear+rewrite for a no-op update.
            if rich_text.plain == self._log_plains[prev_idx]:
                return True
            # Emoji-suffix decoration of the most-recently committed prose line.
            # STR-15: check whether prev_idx was written via write_inline (ImageSpan
            # line). _apply_write_to_log replays via write_with_source and would
            # destroy ImageSpans. If prev is an image line, fall through to a fresh
            # _commit_to_log_inline instead.
            from hermes_cli.tui.inline_prose import ImageSpan
            prev_text = self._log_texts[prev_idx] if prev_idx < len(self._log_texts) else None
            prev_has_image = prev_text is not None and any(
                isinstance(s, ImageSpan) for s in getattr(prev_text, "_spans", [])
            )
            if not prev_has_image:
                # D-6 (I-1): ring check before rewrite blocks cross-turn duplicates.
                # The slot being rewritten is always in the ring under the same norm
                # (emoji-suffix decoration keeps the norm), so exclude it; otherwise
                # the in-place upgrade of the last prose line is dropped.
                _new_norm = _ring_norm(plain)
                if _new_norm != _ring_norm(prev_plain) and _new_norm in self._dup_body_ring:
                    return True  # ring-blocked: content already emitted in a prior turn
                # Route through _apply_write_to_log so no duplicate log entry is created.
                self._apply_write_to_log(prev_idx, rich_text)
            else:
                # Cannot overwrite an inline-image line via _apply_write_to_log (would
                # lose ImageSpans). Fall through to a fresh _commit_to_log_inline.
                self._commit_to_log_inline(spans, rich_text, plain)
        else:
            self._commit_to_log_inline(spans, rich_text, plain)

        # SCP-2 guard sync: _guard_cumulative_prefix is not called on the emoji path,
        # so _guard_last_plain can be left stale at the partial streaming text that
        # preceded the emoji extension. When the duplicate (spaces-for-shortcode) arrives,
        # _guard_cumulative_prefix sees it as a forward extension of that stale partial
        # and bypasses the CSDP-2 ring check. Updating here ensures the non-prefix branch
        # fires and CSDP-2 catches the duplicate.
        self._guard_last_plain = plain

        # SECT-2: arm flag when an emoji-bearing section rule (e.g. `── 🔥 X 🔥 ──`) commits here.
        if _SECTION_RULE_RE.match(plain.rstrip()):
            self._section_rule_pending_blank = True

        if self._prose_callback is not None and plain.strip():
            try:
                self._prose_callback(plain)
            except Exception:
                _log.exception("prose callback failed in _write_prose_inline_emojis")
        return True

    def decrement_emoji_mount(self) -> None:
        """L-SR-3: decrement the emoji-mount counter when an emoji widget is removed.

        Preventive: counter is currently incremented at mount but no removal hook calls
        this method in HEAD. Method is added so the cap can be released by future
        unmount-side code without resorting to recomputation.
        """
        self._emoji_mounts = max(0, self._emoji_mounts - 1)

    def _mount_emoji(self, name: str) -> None:
        """Mount an emoji image widget. Safe to call from either event-loop or worker thread.

        NOTE: Test-only public surface — see `_extract_emoji_refs` note.
        """
        registry = self._emoji_registry
        if registry is None:
            return
        entry = registry.get(name)
        if entry is None:
            return
        panel = self._panel
        app = getattr(panel, "app", None)
        if app is None:
            return
        use_images = self._has_image_support() and entry.pil_image is not None

        def _do_mount() -> None:
            if self._emoji_mounts >= self._MAX_EMOJI_MOUNTS:
                _log.debug(
                    "ResponseFlowEngine._mount_emoji: cap reached (%d), skipping '%s'",
                    self._MAX_EMOJI_MOUNTS, name,
                )
                return
            self._emoji_mounts += 1
            engine_ref = self  # captured for on_unmount closure below
            try:
                if entry.n_frames > 1 and use_images:
                    from hermes_cli.tui.emoji_registry import get_animated_emoji_widget_class
                    cls = get_animated_emoji_widget_class()
                    widget = cls(entry)
                    # M-ST-11: wire decrement so cap releases when widget unmounts.
                    widget.on_unmount = lambda: engine_ref.decrement_emoji_mount()
                    panel.mount(widget)
                elif use_images:
                    from hermes_cli.tui.widgets import InlineImage
                    # Pass image as constructor arg so watch_image fires after
                    # mount when size is valid, not before.
                    img = InlineImage(image=entry.pil_image, max_rows=entry.cell_height)
                    # M-ST-11: wire decrement so cap releases when widget unmounts.
                    img.on_unmount = lambda: engine_ref.decrement_emoji_mount()
                    panel.mount(img)
                # No text fallback — :name: token was stripped from the prose
                # line in process_line before write_with_source was called.
            except Exception:
                # Panel may be removed between call_from_thread scheduling and execution;
                # treat as a no-op. Log at debug so programming errors are still visible.
                _log.debug(
                    "ResponseFlowEngine._mount_emoji: mount failed for '%s'", name, exc_info=True
                )

        if threading.get_ident() == getattr(app, "_thread_id", None):
            # Already on the event-loop thread (async worker path) — call directly.
            _do_mount()
        else:
            app.call_from_thread(_do_mount)

    def reset_first_fence_for_turn(self) -> None:
        """D5: re-arm the fence-open entrance cue for a fresh turn.

        ResponseFlowEngine is constructed once per assistant turn today
        (see widgets/message_panel.py), so __init__ is the natural reset
        path. This method exists for explicit per-turn re-use should a
        future refactor share an engine across turns.
        """
        self._first_fence_in_turn = True

    def flush(self) -> None:
        """Turn ended — close any open code block; flush StreamingBlockBuffer pending state."""
        if self._detached:
            # Panel is gone; discard any pending partial — no widget to write to
            return
        _log.debug("[STREAM-FLUSH] engine=%s state=%s partial_chars=%d committed_lines=%d",
                   type(self).__name__, self._state, len(self._partial), len(self._log_texts))
        if self._partial:
            pending = self._partial
            self._clear_partial_preview()
            self.process_line(pending)
        if self._state == "IN_MATH":
            if self._math_lines:
                self._flush_math_block("\n".join(self._math_lines))
            self._math_lines = []
            self._math_env = ""
            self._math_delim = ""
            self._state = "NORMAL"
            # STR2-1: flush any orphaned _active_block left by _handle_unknown_state
            # recovery that retargeted state to IN_MATH without clearing the block.
            if self._active_block is not None:
                try:
                    self._active_block.flush()
                except Exception:
                    _log.exception("flush(): IN_MATH active_block.flush raised")
                self._active_block = None
        if self._active_block is not None and self._state == "IN_CODE":
            _log.warning(
                "unclosed code fence at message finalize; closing gracefully. "
                "fence_char=%r fence_depth=%d",
                self._fence_char,
                self._fence_depth,
            )
            self._active_block.flush()  # marks FLUSHED, stops spinner
            self._active_block = None
            self._state = "NORMAL"
            self._reset_fence_state()
        elif self._active_block is not None and self._state == "IN_INDENTED_CODE":
            self._active_block.complete(self._skin_vars)
            self._active_block = None
            self._state = "NORMAL"
            # STR-FENCE-CHAR-STALE-IN-FLUSH: indented code has no fence; nothing to reset
        # Orphaned state: _active_block was already cleared by dispatch but
        # _state was not reset.  Reset BEFORE _flush_block_buf below so any
        # state-sensitive buffer logic sees NORMAL.  IN_MATH is handled by the
        # explicit branch above — exclude it here to avoid second-order interference.
        if self._state not in ("NORMAL", "IN_MATH"):
            _log.debug(
                "ResponseFlowEngine.flush: unexpected state=%r with no active block; resetting",
                self._state,
            )
            self._state = "NORMAL"
        # Drain any _block_buf state from process_line(_partial) above so
        # _emit_prose_line starts with an empty buffer (see R-18).
        self._flush_block_buf()
        self._flush_pending_heading()  # drain heading stashed with no following rule
        self._flush_code_fence_buffer()
        self._drain_cite_partial()  # flush any incomplete buffered CITE block as dim text
        self._render_footnote_section()
        self._footnote_defs.clear()
        self._footnote_order.clear()
        self._footnote_def_open = None
        # Mount SourcesBar if any citations were collected.
        # Snapshot _dropped_citation_count here — the reset on the next line
        # races with call_after_refresh otherwise.
        if self._cite_entries and self._citations_enabled:
            self._mount_sources_bar(dropped=self._dropped_citation_count)
        self._cite_entries.clear()
        self._cite_order.clear()
        self._dropped_citation_count = 0
        self._cite_partial_buf = None
        self._emitted_media_urls.clear()
        self._emoji_mounts = 0
        # DA-I M1: per-turn eviction — dedup only within a single turn; clear at
        # turn boundary so keys don't accumulate across unbounded session length.
        _app = getattr(self._panel, "app", None)
        if _app is not None:
            _app._emitted_guardrail_keys.clear()
        self._last_prose_plain = None  # reset per-turn; avoids cross-turn DOUBLE-EMIT false-positives
        self._guard_last_plain = None
        self._guard_tracking = False
        # D-7 (I-4): reset EOPD-3 ratchet index and blank-injection guard so
        # a stale index from a prior turn cannot trigger a cross-turn rewrite.
        self._last_prose_idx = None  # il-stream-1-exempt: flush() cross-turn reset — not a mid-stream mutation
        self._injecting_section_blank = False
        # STR-7/STR-20: reset per-line parser state that is not cleared above
        self._section_rule_pending_blank = False
        self._prev_raw = ""
        self._pending_code_intro = False
        self._list_cont_indent = ""
        self._first_fence_in_turn = True
        # Note: do NOT replace the direct assignment above with only
        # reset_first_fence_for_turn() — ILFLUSH-1 gate requires the
        # literal assignment to be present in this method body.
        self.reset_first_fence_for_turn()  # belt-and-braces in case logic moves
        # STR2-21: reset _block_buf so any lookahead state (setext, table) from
        # the completed turn doesn't bleed into the next turn.
        self._block_buf.reset()
        # H-SR-4: release the streaming guard so deferred _do_reflow can fire.
        # Also clear _inline_emit_seen so a re-emission of identical plain text
        # in a later turn is not silently dropped (M-SR-2).
        if hasattr(self._prose_log, "set_streaming"):
            self._prose_log.set_streaming(False)
        if hasattr(self._prose_log, "_inline_emit_seen"):
            self._prose_log._inline_emit_seen.clear()  # M-SR-2: cross-turn dedup reset

    def _mount_sources_bar(self, dropped: int) -> None:
        """Mount SourcesBar below the panel after the next refresh.

        ``dropped`` must be captured by the caller before any state reset.
        Reading ``self._dropped_citation_count`` inside the deferred
        ``_do_mount`` would race with flush()'s reset of that field to 0.
        """
        from hermes_cli.tui.widgets import SourcesBar
        entries = [(n, *self._cite_entries[n]) for n in self._cite_order]
        panel = self._panel

        def _do_mount() -> None:
            try:
                panel.mount(SourcesBar(entries, dropped=dropped))
            except Exception:
                _log.warning("_mount_sources_bar: failed to mount SourcesBar", exc_info=True)

        panel.call_after_refresh(_do_mount)

    def _render_footnote_section(self) -> None:
        from agent.rich_output import apply_inline_markdown, _to_superscript
        if not self._footnote_defs:
            return
        self._flush_pending_heading()
        self._sync_prose_log()
        sep = Text("─" * 40, style="dim")
        self._dup_trace("footnote_divider", "─" * 40)
        self._commit_to_log(sep, "─" * 40)
        # FDR-1: capture index immediately after commit (mirrors CHR-1 else-arm in _emit_rule).
        self._footnote_divider_indices.add(len(self._log_plains) - 1)
        ref_style = self._skin_vars.get("footnote-ref-color", "dim")
        for label in self._footnote_order:
            # STR5-10: _commit_to_log already syncs via _commit_with_ring; per-iteration
            # _sync_prose_log() was redundant and has been removed.
            body = self._footnote_defs.get(label, "")
            sup = _to_superscript(label)
            # STR-4: apply shortcode substitution before passing to apply_inline_markdown
            body_plain = body
            body_rt = Text(body)
            body_plain, body_rt = _substitute_unicode_shortcodes(body_plain, body_rt, self._emoji_registry)
            styled_body = Text.from_ansi(apply_inline_markdown(body_plain))
            line = Text()
            line.append(sup + " ", style=ref_style)
            line.append_text(styled_body)
            self._dup_trace("footnote_ref", sup + " " + body_plain)
            self._commit_to_log(line, sup + " " + body_plain)

    # ------------------------------------------------------------------
    # Math helpers
    # ------------------------------------------------------------------

    def _apply_inline_math(self, line: str) -> str:
        """Replace $...$ and $$...$$ spans in a prose line with unicode approximations."""
        if "$" not in line:
            return line

        # $$...$$ inline (within a line, not the full line) — always treat as math
        def replace_double_math(m: re.Match) -> str:  # type: ignore[type-arg]
            return _get_math_renderer().render_unicode(m.group(1))

        line = _INLINE_DOUBLE_MATH_RE.sub(replace_double_math, line)

        if "$" not in line:
            return line

        def replace_math(m: re.Match) -> str:  # type: ignore[type-arg]
            inner = m.group(1)
            # Only substitute when it looks like math (not currency / shell vars)
            if "\\" in inner or "^" in inner or "_" in inner:
                return _get_math_renderer().render_unicode(inner)
            return m.group(0)

        return _INLINE_MATH_RE.sub(replace_math, line)

    def _flush_math_block(self, latex: str) -> None:
        """Render a collected block-math expression and mount/write result."""
        from hermes_cli.tui.kitty_graphics import get_caps, GraphicsCap
        caps = get_caps()
        use_image = (
            self._math_enabled
            and self._math_renderer_mode != "unicode"
            and caps != GraphicsCap.NONE
        )
        if not use_image:
            # Synchronous unicode fallback — write as italic prose
            unicode_repr = _get_math_renderer().render_unicode(latex)
            self._flush_pending_heading()
            self._sync_prose_log()
            t = Text(f"  {unicode_repr}  ", style="italic")
            self._dup_trace("math_sync_unicode", unicode_repr)
            self._commit_to_log(t, unicode_repr)
            return

        # Async image path — dispatch to worker thread
        _app = getattr(self._panel, "app", None)
        if _app is None or not hasattr(_app, "run_worker"):
            # Panel detached / app missing — fall back to synchronous unicode write.
            unicode_repr = _get_math_renderer().render_unicode(latex)
            self._flush_pending_heading()
            self._sync_prose_log()
            t = Text(f"  {unicode_repr}  ", style="italic")
            self._dup_trace("math_sync_unicode", unicode_repr)
            self._commit_to_log(t, unicode_repr)
            return

        dpi = self._math_dpi
        max_rows = self._math_max_rows
        latex_copy = latex  # avoid closure over mutable

        # M-ST-13: stop event allows teardown() to signal the worker to exit early.
        stop_event = threading.Event()
        self._math_render_stop_event = stop_event

        def _render_worker() -> None:
            try:
                if self._detached or stop_event.is_set():
                    return
                _app2 = getattr(self._panel, "app", None)
                if _app2 is None:
                    return  # panel disappeared mid-render; drop result
                try:
                    path = _get_math_renderer().render_block(latex_copy, dpi=dpi)
                except Exception:
                    _log.exception("math render_block failed; falling back to unicode")
                    if not (self._detached or stop_event.is_set()):
                        try:
                            unicode_repr = _get_math_renderer().render_unicode(latex_copy)
                            safe_call_from_thread(_app2, self._mount_math_unicode, unicode_repr)
                        except Exception:
                            _log.exception("math fallback render_unicode also failed; dropping block")
                    return
                if self._detached or stop_event.is_set():
                    return
                if path is None:
                    unicode_repr = _get_math_renderer().render_unicode(latex_copy)
                    safe_call_from_thread(_app2, self._mount_math_unicode, unicode_repr)
                else:
                    safe_call_from_thread(_app2, self._mount_math_image, path, max_rows, latex_copy)
            except Exception:
                _log.exception("worker body crashed: _render_worker")
                # il-ex3: _log per existing module convention

        _app.run_worker(_render_worker, thread=True)

    def _mount_math_unicode(self, unicode_repr: str) -> None:
        """App-thread: write unicode math fallback to prose log.

        Late-arriving from worker thread via call_from_thread (see _flush_math_block).
        Appends a NEW logical line (math block) — instrumented as primary commit,
        not routed through _apply_write_to_log (no prior committed_idx to update).
        """
        if self._detached:  # M-ST-4: guard against late arrival after teardown
            return
        # Event-loop only: mutates _commit_to_log / _logical_index / _log_texts / _log_plains.
        self._sync_prose_log()
        t = Text(f"  {unicode_repr}  ", style="italic")
        self._dup_trace("math_unicode_late", unicode_repr)
        self._commit_to_log(t, unicode_repr)

    def _mount_math_image(self, path: "Path", max_rows: int, latex: str = "") -> None:
        """App-thread: mount MathBlockWidget for a rendered PNG."""
        if self._detached:  # M-ST-4: guard against late arrival after teardown
            return
        try:
            from hermes_cli.tui.widgets import MathBlockWidget
            widget = MathBlockWidget(image_path=path, max_rows=max_rows, latex=latex)
            self._panel._mount_nonprose_block(widget)
        except Exception:
            _log.warning(
                "ResponseFlowEngine._mount_math_image: mount failed (path=%s)", path, exc_info=True
            )
            # STR2-10: delete the temp file when the panel is detached or unmounted
            # so temporary math PNGs do not accumulate on disk.
            try:
                os.unlink(path)
            except OSError:  # il-ex-1-exempt: best-effort cleanup; file may already be gone
                pass


    def refresh_skin(self, css_vars: dict[str, str]) -> None:
        """Called from HermesApp.apply_skin() after hot-reload.

        Updates _skin_vars and _pygments_theme.  Effect on existing blocks: none
        (completed and streaming blocks keep their construction-time theme).
        Effect on new blocks: next _open_code_block() uses the updated theme.
        """
        self._skin_vars = css_vars
        self._pygments_theme = css_vars.get("preview-syntax-theme", "monokai")

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _commit_prose_line(self, inline_ansi: str, plain: str) -> None:
        """Write a prose line, buffering numbered-code lines for InlineCodeFence.

        §5.11.2: lines matching ^\\s*\\d{1,3}\\s*|\\s+\\S are buffered.
        When ≥ 2 buffered lines and the next line doesn't match (or paragraph
        break), flush as InlineCodeFence widget. Lines that don't match go
        to normal prose path.
        """
        if _NUMBERED_LINE_RE.match(plain):
            if not self._code_fence_buffer:
                _log.debug("[STREAM-BUF] InlineCodeFence buffering started (first numbered line)")
            if len(self._code_fence_buffer) < _MAX_CODE_FENCE_BUFFER:
                self._code_fence_buffer.append(plain)
            else:
                _log.debug(
                    "code fence buffer cap (%d lines) reached; dropping overflow line",
                    _MAX_CODE_FENCE_BUFFER,
                )
        else:
            self._flush_code_fence_buffer()
            rich_text = Text.from_ansi(normalize_ansi_for_render(inline_ansi))
            if not self._write_prose_inline_emojis(rich_text, plain):
                plain, rich_text = _substitute_unicode_shortcodes(
                    plain, rich_text, self._emoji_registry
                )
                self._write_prose(rich_text, plain)

    def _flush_code_fence_buffer(self) -> None:
        """Flush any buffered numbered-code lines.  # il-glyph-exempt: pre-DSR literal

        If buffer has ≥ 2 lines → mount InlineCodeFence widget.
        If buffer has < 2 → write to prose log normally.
        """
        buf = self._code_fence_buffer
        if not buf:
            return
        self._flush_pending_heading()
        _log.debug(
            "[STREAM-BUF] InlineCodeFence flushing %d lines → %s",  # il-glyph-exempt: pre-DSR literal
            len(buf),
            "widget" if len(buf) >= 2 else "prose",
        )
        self._code_fence_buffer = []
        if len(buf) >= 2:
            # Mount as InlineCodeFence widget
            fence = InlineCodeFence(lines=buf)
            try:
                self._panel._mount_nonprose_block(fence)
                self._sync_prose_log()
            except Exception:
                _log.debug(
                    "ResponseFlowEngine._flush_code_fence_buffer: InlineCodeFence mount failed;"
                    " falling back to prose (%d lines)",
                    len(buf),
                    exc_info=True,
                )
                # Fallback: write as plain prose
                for line in buf:
                    self._dup_trace("ansi_block_fallback", line)
                    rt = Text.from_ansi(line)
                    plain = strip_ansi(line)
                    # STR-4: apply shortcode substitution before committing
                    plain, rt = _substitute_unicode_shortcodes(plain, rt, self._emoji_registry)
                    self._commit_to_log(rt, plain)
        else:
            # Single line — write as plain prose
            for line in buf:
                self._dup_trace("ansi_block_single", line)
                rt = Text.from_ansi(line)
                plain = strip_ansi(line)
                # STR-4: apply shortcode substitution before committing
                plain, rt = _substitute_unicode_shortcodes(plain, rt, self._emoji_registry)
                self._commit_to_log(rt, plain)

    def _emit_prose_line(self, raw: str) -> None:
        """Render one already-resolved prose line through the full inline pipeline."""
        block_result = self._block_buf.process_line(raw)
        if block_result is None:
            return
        if _is_horizontal_rule(block_result):
            self._emit_rule()
            return
        inline_ansi = self._style_prose_line(block_result)
        self._sync_prose_log()
        plain = strip_ansi(inline_ansi)
        rich_text = Text.from_ansi(normalize_ansi_for_render(inline_ansi))
        if not self._write_prose_inline_emojis(rich_text, plain):
            plain, rich_text = _substitute_unicode_shortcodes(plain, rich_text, self._emoji_registry)
            self._stash_or_commit_prose(block_result, inline_ansi, rich_text, plain)
        else:
            self._flush_code_fence_buffer()

    def _emit_rule(self) -> None:
        """Emit a width-bounded horizontal rule to the prose log.

        If a heading was stashed in _pending_heading, combine heading + rule into
        one _commit_to_log call so Textual cannot interleave them.
        """
        # STR2-8: _sync_prose_log() must run first so _prose_log identity is stable
        # before the ring check and rule construction. (Prior order called _sync_prose_log
        # after the ring check, meaning a log-identity change between ring-check and rule
        # creation could produce a width-mismatch rule or mutate the wrong log state.)
        self._sync_prose_log()
        # CSDP-2.B: ring check after _sync_prose_log so prose_log identity is up-to-date.
        if self._pending_heading is not None:
            rt, plain = self._pending_heading
            heading_key = _ring_norm(plain)  # plain is pre-strip; see Known Limitation
            if _is_dedup_candidate(plain) and heading_key in self._dup_body_ring:
                self._pending_heading = None
                _log.debug("CSDP-2.B: suppressed duplicate heading+rule; key=%r", heading_key[:60])
                return
        rule = _make_rule(self._prose_log)
        if self._pending_heading is not None:
            rt, plain = self._pending_heading
            heading_key = _ring_norm(plain)
            self._pending_heading = None
            combined = rt.copy()
            combined.append("\n")
            combined.append_text(rule)
            self._commit_to_log(combined, plain + "\n---")
            # CSDP-2.A Part 3: add heading to ring so future duplicates are caught.
            # STR-10: also add combined heading+rule key so the composite is independently
            # ring-tracked, allowing standalone headings with the same text to emit later.
            if _is_dedup_candidate(plain):
                # il-stream-2-exempt: heading+rule uses compound ring key; bypass is intentional
                self._ring_add(heading_key)  # il-stream-1-exempt: CSDP-2.A heading dedup, not a prose commit
                combined_key = _ring_norm(plain + "\n---")
                # il-stream-2-exempt: heading+rule uses compound ring key; bypass is intentional
                self._ring_add(combined_key)  # il-stream-1-exempt: CSDP-2.A heading+rule composite key
        else:
            self._dup_trace("hr", "---")
            self._commit_to_log(rule, "---")
            # CHR-1: track this entry for resize-time width re-derivation.
            # Standalone HRs only; combined heading+rule is out of scope (the
            # entry's Text bundles heading text and rule into one Strip).
            # _log_plains[-1] == "---" guard handles dedup-drop case where
            # the commit was suppressed and _log_plains did not advance.
            if self._log_plains and self._log_plains[-1] == "---":
                self._hr_logical_indices.add(len(self._log_plains) - 1)

    def _flush_block_buf(self) -> None:
        """Emit any pending StreamingBlockBuffer state to the prose log."""
        result = self._block_buf.flush()
        if result is not None:
            # result may be multi-line (e.g. rendered table) — split and emit each
            # empty string = trailing blank line, must still be emitted
            lines_out = result.splitlines() if result else [""]
            for line in lines_out:
                if _is_horizontal_rule(line):
                    self._emit_rule()
                    continue
                list_ci = _detect_list_cont_indent(line)
                if list_ci:
                    self._list_cont_indent = list_ci
                else:
                    stripped = line.strip()
                    if (stripped == ""
                        or _HR_RE.match(stripped)
                        or _FENCE_OPEN_RE.match(stripped)
                        or _LIST_PREFIX_RE.match(line)):
                        self._list_cont_indent = ""
                    elif self._list_cont_indent and not line[0:1].isspace():
                        self._list_cont_indent = ""
                inline_ansi = self._style_prose_line(line)
                if list_ci:
                    inline_ansi = _apply_cont_indent_ansi(inline_ansi, list_ci, self._get_prose_width())
                self._sync_prose_log()
                plain = strip_ansi(inline_ansi)
                rich_text = Text.from_ansi(normalize_ansi_for_render(inline_ansi))
                if not self._write_prose_inline_emojis(rich_text, plain):
                    plain, rich_text = _substitute_unicode_shortcodes(plain, rich_text, self._emoji_registry)
                    self._stash_or_commit_prose(line, inline_ansi, rich_text, plain)
                else:
                    self._flush_code_fence_buffer()

    def _mount_code_block(self, block: "StreamingCodeBlock") -> None:
        """Mount block into output DOM. Override in subclasses."""
        if not getattr(self._panel, "is_mounted", False):
            _log.debug(
                "ResponseFlowEngine._mount_code_block: panel unmounted, skipping block mount"
            )
            self._detached = True
            return
        self._panel._mount_nonprose_block(block)

    def _open_code_block(self, lang: str) -> "StreamingCodeBlock":
        """Mount a StreamingCodeBlock in timeline order and retarget prose."""
        from hermes_cli.tui.widgets import StreamingCodeBlock

        block = StreamingCodeBlock(lang=lang, pygments_theme=self._pygments_theme)
        self._mount_code_block(block)
        self._active_block = block
        self._sync_prose_log()
        return block

    def _emit_complete_code_block(self, lines: list[str], lang: str = "") -> None:
        """Mount a code block and finalize it after the next refresh."""
        self._flush_pending_heading()
        block = self._open_code_block(lang)
        for line in lines:
            block.append_line(line)
        self._active_block = None
        self._panel.call_after_refresh(block.complete, dict(self._skin_vars))


# ---------------------------------------------------------------------------
# ReasoningFlowEngine
# ---------------------------------------------------------------------------

class ReasoningFlowEngine(ResponseFlowEngine):
    """ResponseFlowEngine variant for ReasoningPanel.

    Key differences vs ResponseFlowEngine:
    - _prose_log is a _DimRichLogProxy — all prose writes get dim italic
    - _sync_prose_log wraps each prose section with a dim proxy
    - Code blocks mounted inside ReasoningPanel, not MessagePanel
    - _emit_rule writes directly to _reasoning_log (no _plain_lines proxy needed)
    """

    def __init__(self, *, panel: "ReasoningPanel") -> None:  # type: ignore[override]
        self._init_fields()
        self._panel = panel  # type: ignore[assignment]
        self._prose_log: _DimRichLogProxy = _DimRichLogProxy(  # type: ignore[assignment]
            panel._reasoning_log, panel._plain_lines
        )
        # RHR-1: wire CHR-1 backref on the UNDERLYING InlineProseLog (not the
        # proxy). InlineProseLog.on_resize (prose.py:400) calls back via
        # _response_engine. _tracked_prose_log lets teardown() clear it.
        panel._reasoning_log._response_engine = self
        self._tracked_prose_log = panel._reasoning_log
        # Pull skin vars from the owning app so reasoning code blocks + footnote
        # refs honour the active skin (see B-1). Safe even when app is missing in
        # tests — fall back to the previous defaults.
        _app_b1 = getattr(panel, "app", None)
        if _app_b1 is not None and hasattr(_app_b1, "get_css_variables"):
            try:
                self._skin_vars = _app_b1.get_css_variables() or {}
            except Exception:
                _log.exception("ReasoningFlowEngine: get_css_variables failed; defaulting to empty")
                self._skin_vars = {}
        else:
            self._skin_vars = {}
        self._pygments_theme = self._skin_vars.get("preview-syntax-theme", "monokai")
        # Math disabled in reasoning output (Non-Goal per spec)
        self._math_enabled = False
        self._math_renderer_mode = "unicode"
        self._mermaid_enabled = False
        # Citations gated on BOTH app flag AND _reasoning_rich_prose
        _rp = getattr(_app_b1, "_reasoning_rich_prose", True)
        self._citations_enabled = getattr(_app_b1, "_citations_enabled", True) and _rp
        # Emoji gated on _emoji_reasoning
        _rp_emoji = getattr(_app_b1, "_emoji_reasoning", True)
        _app = _app_b1
        self._emoji_registry = getattr(_app, "_emoji_registry", None) if _rp_emoji else None
        self._emoji_images_enabled = getattr(_app, "_emoji_images_enabled", True) and _rp_emoji

    def process_line(self, raw: str) -> None:
        """Override: flush block buffer immediately after every line.

        ResponseFlowEngine keeps one line pending in StreamingBlockBuffer for
        setext/table lookahead, which causes visible lag during streaming and a
        flash in typewriter mode (content disappears from live_line before
        appearing in the log). Flushing after every call eliminates the lag.

        Tradeoff: setext headings (`Heading\\n========`) and pipe tables render
        as their constituent lines (no setext promotion, no table widget). Both
        are rare in reasoning output. Pinned by
        test_reasoning_engine_setext_renders_as_two_prose_lines.
        """
        super().process_line(raw)
        self._flush_block_buf()

    def _sync_prose_log(self) -> None:
        """Retarget dim prose after code, preserving the old section's reflow state."""
        if self._panel._reasoning_log is self._tracked_prose_log:
            return
        super()._sync_prose_log()
        self._prose_log = _DimRichLogProxy(self._tracked_prose_log, self._panel._plain_lines)

    def _mount_code_block(self, block: "StreamingCodeBlock") -> None:
        """Mount dim code block inside ReasoningPanel, above the live line."""
        if not getattr(self._panel, "is_mounted", False):
            _log.debug(
                "ReasoningFlowEngine._mount_code_block: panel unmounted, skipping block mount"
            )
            self._detached = True
            return
        block.add_class("reasoning-code-block")
        self._panel._mount_reasoning_code_block(block)

    def _render_footnote_section(self) -> None:
        _app = getattr(self._panel, "app", None)
        if not getattr(_app, "_reasoning_rich_prose", True):
            return
        super()._render_footnote_section()

    def _emit_rule(self) -> None:
        super()._emit_rule()  # parent uses write_with_source which the proxy handles
