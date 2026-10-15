# Math Formula & Chart Inline Display — Spec

**Status:** Approved  
**Date:** 2026-04-19  
**Priority:** P1  
**Depends on:** kitty-graphics (implemented), response-flow-chunk (implemented)  
**Goal:** Automatically detect, render, and display LaTeX/math formulas and diagrams inline in the TUI, respecting terminal graphics capability.

---

## 1. Problem Statement

The agent regularly produces mathematical notation, equations, and diagrams. Currently:

- LaTeX inline math (`$E=mc^2$`) renders as raw source text — unreadable in complex expressions
- Block math (`$$\int_0^\infty f(x)\,dx$$`, `\[...\]`) renders as a code-like block with no visual structure
- Mermaid diagrams in code fences (` ```mermaid `) render as syntax-highlighted text — the diagram is invisible
- Matplotlib charts are already captured and displayed (working via `_MATPLOTLIB_CAPTURE_SNIPPET` + `MEDIA:` pipeline)

Users working on math, science, or architecture get degraded output compared to notebook or web interfaces.

---

## 2. Design Goals

- **G1** — Block math (`$$...$$`, `\[...\]`, `\begin{equation}`) renders as an image (TGP/Sixel/Halfblock) or unicode approximation (fallback), not raw LaTeX source.
- **G2** — Inline math (`$...$`) is replaced with unicode symbol approximation in prose lines — works at all graphics capability levels.
- **G3** — Mermaid code fences render to a PNG image via `mmdc` when available; gracefully fall back to syntax-highlighted code when `mmdc` is absent.
- **G4** — All rendering is off the event loop (worker thread); DOM mutations happen on the app thread.
- **G5** — Output mode respected: image quality degrades gracefully TGP → Sixel → Halfblock → Unicode with no crashes.
- **G6** — Zero config required: `display.math: auto` detects capability and picks the best renderer. Opt-out via `display.math: off`.
- **G7** — No new required dependencies: matplotlib (already a dep) handles block math rendering. `mmdc` mermaid CLI is optional.
- **G8** — Matplotlib charts continue working unchanged (existing MEDIA: pipeline).

---

## 3. Non-Goals

- **Inline math as images** — embedding PNG images inline within prose text flow is not practical in Textual's Rich text pipeline. Inline `$...$` uses unicode substitution only.
- **Full LaTeX document rendering** — no `\documentclass`, `\usepackage`, `\begin{document}`. Only math mode.
- **Interactive formula editing** — formulas are display-only.
- **Plotly/Vega-Lite capture** — requires `kaleido` (heavy dep); deferred. Matplotlib already works.
- **CSV auto-charting** — auto-detecting tabular data and generating charts is out of scope.
- **Formula evaluation / CAS** — no sympy integration, no symbolic computation.
- **`\begin{tikzpicture}` or complex LaTeX environments** — only standard math environments.
- **Inline math in `ReasoningPanel`** — `ReasoningFlowEngine` processes reasoning text; inline math substitution in the reasoning panel is deferred. Only `ResponseFlowEngine` (main assistant output) gets math support in this spec.

---

## 4. Output Mode Matrix

| Content type | TGP | Sixel | Halfblock | None (CAPS) |
|---|---|---|---|---|
| Block math `$$...$$` | PNG → InlineImage (TGP) | PNG → InlineImage (Sixel) | PNG → InlineImage (Halfblock) | Unicode symbols |
| Block math `\[...\]` | same | same | same | same |
| `\begin{equation}` | same | same | same | same |
| Inline math `$...$` | Unicode symbols | Unicode symbols | Unicode symbols | Unicode symbols |
| Mermaid fence | PNG via mmdc → InlineImage | same | same | Syntax-highlighted code |
| Matplotlib chart | Existing MEDIA: pipeline (unchanged) | same | same | same |

**Rationale for inline-always-unicode:** Textual's `CopyableRichLog` writes `rich.Text` objects; there is no mechanism to splice a widget into the middle of a text line. Block elements (separate lines/widgets) are straightforward; inline image injection is not.

---

## 5. Math Detection

### 5.1 Block math delimiters

Detected by `ResponseFlowEngine` as a special block type, analogous to code fences. When a line matches a block math open pattern, the engine transitions to `IN_MATH` state and collects lines until the close delimiter.

```python
# In response_flow.py — module-level patterns
_BLOCK_MATH_OPEN_RE = re.compile(
    r"^\$\$\s*$"                       # $$ alone on a line
    r"|^\\\[\s*$"                       # \[ alone
    r"|^\\begin\{(equation|align|gather|multline|eqnarray)\*?\}\s*$"
)
_BLOCK_MATH_CLOSE_RE = re.compile(
    r"^\$\$\s*$"
    r"|^\\\]\s*$"
    r"|^\\end\{(equation|align|gather|multline|eqnarray)\*?\}\s*$"
)

# Single-line block math: $$expr$$ on one line (no newline inside)
_BLOCK_MATH_ONELINE_RE = re.compile(r"^\$\$(.+)\$\$\s*$")
```

State machine addition:
```python
State = Literal["NORMAL", "IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE", "IN_MATH"]
```

### 5.2 Inline math detection

Applied to prose lines in NORMAL state BEFORE writing to `CopyableRichLog`. Scans for `$...$` patterns not preceded by `$` (avoids `$$`). Replaces with unicode approximation.

```python
# Conservative inline math: $ followed by non-space, closed by $ not preceded by space
# Excludes currency: requires at least one backslash OR Greek letter pattern
_INLINE_MATH_RE = re.compile(
    r"(?<!\$)\$"          # open $, not preceded by $
    r"([^$\n]{1,120})"    # content: 1–120 chars, no newline
    r"(?<!\s)\$"          # close $, not preceded by whitespace
)
```

**False-positive guard:** Apply inline substitution only when the content contains at least one of:
- A backslash (`\alpha`, `\frac`, etc.)
- `^` or `_` operators
- Common math operators: `\leq`, `\geq`, `\neq`, `\approx`, `\cdot`, `\times`

This avoids marking `$100 off` or `$HOME` as math.

### 5.3 Mermaid fence detection

No new detection needed. `_FENCE_OPEN_RE` already captures language. Add `"mermaid"` to a handled-language set in `StreamingCodeBlock.complete()`.

---

## 6. Math Rendering Pipeline

### 6.1 New module: `hermes_cli/tui/math_renderer.py`

```python
class MathRenderer:
    """Render LaTeX math expressions to PNG or unicode approximation."""

    def render_block(self, latex: str, dpi: int = 150) -> Path | None:
        """Render block math to a PNG file. Returns path or None on failure."""

    def render_unicode(self, latex: str) -> str:
        """Approximate LaTeX expression as unicode. Always succeeds."""
```

**`render_block` implementation** — uses `matplotlib.mathtext`:

```python
def render_block(self, latex: str, dpi: int = 150) -> Path | None:
    import matplotlib.pyplot as plt
    import matplotlib
    import tempfile
    matplotlib.use("Agg")   # off-screen backend

    # Wrap in $...$ if not already wrapped (mathtext requires it)
    expr = latex.strip()
    if not (expr.startswith("$") and expr.endswith("$")):
        expr = f"${expr}$"

    fig = plt.figure(figsize=(0.01, 0.01))
    fig.text(0.5, 0.5, expr, fontsize=14, ha="center", va="center",
             color="white", fontfamily="serif")
    fig.patch.set_alpha(0)

    # Auto-size: render at fixed size, crop tight
    tmp = tempfile.NamedTemporaryFile(suffix=".png", prefix="hermes_math_", delete=False)
    try:
        fig.savefig(tmp.name, dpi=dpi, bbox_inches="tight",
                    transparent=True, facecolor="none")
        plt.close(fig)
        return Path(tmp.name)
    except Exception:
        plt.close(fig)
        tmp.unlink(missing_ok=True)
        return None
```

**`render_unicode` implementation** — lookup table + simple pattern substitution:

```python
_SYMBOL_TABLE: dict[str, str] = {
    # Greek lowercase
    r"\alpha": "α", r"\beta": "β", r"\gamma": "γ", r"\delta": "δ",
    r"\epsilon": "ε", r"\zeta": "ζ", r"\eta": "η", r"\theta": "θ",
    r"\iota": "ι", r"\kappa": "κ", r"\lambda": "λ", r"\mu": "μ",
    r"\nu": "ν", r"\xi": "ξ", r"\pi": "π", r"\rho": "ρ",
    r"\sigma": "σ", r"\tau": "τ", r"\upsilon": "υ", r"\phi": "φ",
    r"\chi": "χ", r"\psi": "ψ", r"\omega": "ω",
    # Greek uppercase
    r"\Alpha": "Α", r"\Beta": "Β", r"\Gamma": "Γ", r"\Delta": "Δ",
    r"\Epsilon": "Ε", r"\Theta": "Θ", r"\Lambda": "Λ", r"\Xi": "Ξ",
    r"\Pi": "Π", r"\Sigma": "Σ", r"\Phi": "Φ", r"\Psi": "Ψ", r"\Omega": "Ω",
    # Operators
    r"\cdot": "·", r"\times": "×", r"\div": "÷", r"\pm": "±", r"\mp": "∓",
    r"\leq": "≤", r"\geq": "≥", r"\neq": "≠", r"\approx": "≈",
    r"\equiv": "≡", r"\sim": "∼", r"\simeq": "≃", r"\propto": "∝",
    # Set / logic
    r"\in": "∈", r"\notin": "∉", r"\subset": "⊂", r"\supset": "⊃",
    r"\cup": "∪", r"\cap": "∩", r"\emptyset": "∅",
    r"\forall": "∀", r"\exists": "∃", r"\neg": "¬",
    r"\land": "∧", r"\lor": "∨", r"\implies": "⟹", r"\iff": "⟺",
    # Calculus / analysis
    r"\infty": "∞", r"\partial": "∂", r"\nabla": "∇",
    r"\int": "∫", r"\oint": "∮", r"\sum": "∑", r"\prod": "∏",
    r"\sqrt": "√", r"\lim": "lim",
    # Arrows
    r"\to": "→", r"\leftarrow": "←", r"\Rightarrow": "⇒",
    r"\Leftarrow": "⇐", r"\leftrightarrow": "↔", r"\Leftrightarrow": "⟺",
    r"\uparrow": "↑", r"\downarrow": "↓",
    # Misc
    r"\circ": "∘", r"\bullet": "•", r"\ldots": "…", r"\cdots": "⋯",
    r"\prime": "′", r"\dagger": "†", r"\hbar": "ℏ",
    r"\mathbb{R}": "ℝ", r"\mathbb{N}": "ℕ", r"\mathbb{Z}": "ℤ",
    r"\mathbb{Q}": "ℚ", r"\mathbb{C}": "ℂ",
}

_SUPERSCRIPT_MAP = str.maketrans("0123456789+-=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ")
_SUBSCRIPT_MAP   = str.maketrans("0123456789aeijnorstuvx", "₀₁₂₃₄₅₆₇₈₉ₐₑᵢⱼₙₒᵣₛₜᵤᵥₓ")
```

Substitution order:
1. Replace `\mathbf{x}` → `𝐱`, `\mathit{x}` → `𝑥` (common font commands)
2. Replace `\frac{a}{b}` → `(a)/(b)` (no good unicode fraction for general expressions)
3. Replace `x^{2}` / `x^2` → `x²` using superscript table (single-char exponents only)
4. Replace `x_{n}` / `x_n` → `xₙ` using subscript table (single-char subscripts only)
5. Replace all `_SYMBOL_TABLE` entries
6. Strip remaining `{` `}` `\` that couldn't be resolved

### 6.2 Block math widget flow

On `ResponseFlowEngine` detecting `IN_MATH` close:
1. Join collected lines into `latex_src: str`
2. Check `GraphicsCap` (read from `get_caps()`)
3. If `NONE` or `display.math_renderer == "unicode"`: call `render_unicode(latex_src)`, write as a styled `Static` or prose line
4. If `TGP`/`SIXEL`/`HALFBLOCK` and `display.math == "auto|on"`: dispatch to worker thread:
   - Worker calls `MathRenderer().render_block(latex_src)` → PNG path
   - On success: mount `MathBlockWidget` (thin wrapper over `InlineImage`) at current position
   - On failure (matplotlib parse error, etc.): fall back to unicode render

`MathBlockWidget` is a thin `Widget` with a top-margin label ("Math expression:") and an `InlineImage` child. This gives the user visual context that it's a rendered formula, not just a random image.

### 6.3 Inline math substitution

Applied in `ResponseFlowEngine.process_line()` within the `self._state == "NORMAL"` block, on the **raw** (unprocessed) input line **before** `apply_block_line` / `apply_inline_markdown` runs. Operating on raw text avoids $-signs inside ANSI escape codes and ensures markdown link `[text]($url)` patterns aren't broken by premature substitution.

```python
def _apply_inline_math(self, line: str) -> str:
    """Replace $...$ spans with unicode approximations."""
    if "$" not in line:
        return line
    def replace_math(m: re.Match) -> str:
        inner = m.group(1)
        # Only substitute if it looks like math (backslash or ^/_ present)
        if "\\" in inner or "^" in inner or "_" in inner:
            return _math_renderer.render_unicode(inner)
        return m.group(0)  # leave unchanged
    return _INLINE_MATH_RE.sub(replace_math, line)
```

Module-level singleton `_math_renderer = MathRenderer()` in `response_flow.py`.

---

## 7. Mermaid Diagram Support

### 7.1 Detection

`StreamingCodeBlock.complete()` checks `self._lang == "mermaid"`. If true and `display.mermaid != "off"`:
- Calls `_try_render_mermaid(self._code_lines)`

### 7.2 `_try_render_mermaid(lines: list[str]) -> Path | None`

New function in `math_renderer.py`:

```python
def render_mermaid(src: str) -> Path | None:
    """Render mermaid diagram via mmdc CLI. Returns PNG path or None."""
    import shutil, subprocess, tempfile
    mmdc = shutil.which("mmdc") or shutil.which("npx")
    if mmdc is None:
        return None
    inp = tempfile.NamedTemporaryFile(suffix=".mmd", delete=False, mode="w")
    inp.write(src)
    inp.close()
    out = tempfile.NamedTemporaryFile(suffix=".png", prefix="hermes_mermaid_", delete=False)
    out.close()
    try:
        cmd = [mmdc, "-i", inp.name, "-o", out.name, "-b", "transparent"]
        if mmdc.endswith("npx"):
            cmd = ["npx", "-y", "@mermaid-js/mermaid-cli", "-i", inp.name,
                   "-o", out.name, "-b", "transparent"]
        result = subprocess.run(cmd, capture_output=True, timeout=15)
        if result.returncode == 0 and Path(out.name).stat().st_size > 0:
            return Path(out.name)
    except Exception:
        pass
    finally:
        Path(inp.name).unlink(missing_ok=True)
    return None
```

### 7.3 Mounting in StreamingCodeBlock

`complete()` for mermaid:
1. Dispatch `_try_render_mermaid` to worker thread (subprocess must stay off event loop)
2. Worker returns PNG path or None via `call_from_thread`
3. On success: mount `InlineImage(image=path, max_rows=40)` as a sibling below the code block (not replacing it — user can see the source)
4. On failure: keep existing syntax-highlighted code block unchanged (graceful degradation)

```python
# In StreamingCodeBlock — new method
def _on_mermaid_rendered(self, path: Path | None) -> None:
    """Called on app thread after worker renders mermaid diagram."""
    if path is None:
        return  # leave code block as-is
    from hermes_cli.tui.widgets import InlineImage
    try:
        # Mount as sibling BELOW this code block inside the parent container.
        # Must use self.parent.mount(..., after=self), NOT self.mount(..., after=self)
        # — the latter uses the Textual anchor-resolution gotcha where a non-child
        # anchor silently redirects the container to anchor.parent (fragile).
        self.parent.mount(InlineImage(image=path, max_rows=40), after=self)
    except Exception:
        pass
```

---

## 8. Configuration

Add to `DEFAULT_CONFIG["display"]` in `hermes_cli/config.py`:

```yaml
display:
  # existing fields...
  math: "auto"            # auto|on|off — render LaTeX block math as images
  math_renderer: "auto"   # auto|image|unicode — image uses matplotlib; unicode always uses symbol table
  mermaid: "auto"         # auto|on|off — render mermaid fences via mmdc if available
  math_dpi: 150           # DPI for math PNG rendering (higher = sharper at small sizes)
  math_max_rows: 12       # max height in terminal rows for math images
```

**`auto` semantics:**
- `math: auto` — on when `GraphicsCap != NONE`, otherwise unicode-only
- `math_renderer: auto` — `image` when `GraphicsCap != NONE` and matplotlib available, else `unicode`
- `mermaid: auto` — on when `mmdc` or `npx` is in PATH; off otherwise

---

## 9. Pipeline Integration Points

### 9.1 `ResponseFlowEngine` (`response_flow.py`)

- Add `IN_MATH` to `_state` literal: `Literal["NORMAL", "IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE", "IN_MATH"]`
- Add `_math_lines: list[str] = []` and `_math_env: str = ""` buffer fields in `__init__`
- Module-level singleton: `_math_renderer: MathRenderer` (imported lazily at module level after class def)
- In `process_line()`, within the `self._state == "NORMAL"` block: add `_BLOCK_MATH_ONELINE_RE` check and `_BLOCK_MATH_OPEN_RE` check **before** the existing `_FENCE_OPEN_RE` match — `$$` would otherwise collide with fence detection
- In `process_line()`, add `if self._state == "IN_MATH":` block after existing `IN_SOURCE_LIKE` block: accumulate lines; on `_BLOCK_MATH_CLOSE_RE` match call `_flush_math_block()` and reset to `NORMAL`
- `_flush_math_block()`: runs unicode path synchronously OR dispatches image path to worker via `self._panel.app.run_worker(fn, thread=True)`; result comes back via `self._panel.app.call_from_thread(self._mount_math_widget, widget)`
- `_mount_math_widget(widget)`: app-thread method; calls `self._panel._mount_nonprose_block(widget)` to place widget in DOM order (mirrors `_mount_code_block`)
- `_apply_inline_math(raw: str) -> str`: transforms the **raw** (unprocessed) line **before** `apply_block_line` / `apply_inline_markdown` runs; only called when `self._state == "NORMAL"` and `_math_enabled` is True
- `flush()`: add `IN_MATH` cleanup branch — if `_math_lines` non-empty, render as unicode and clear state (mirrors existing `IN_CODE` flush path)
- Config access: read `panel.app._math_enabled`, `panel.app._math_renderer`, `panel.app._mermaid_enabled` in `__init__` and store as `self._math_enabled: bool`, `self._math_renderer: str`, `self._mermaid_enabled: bool`

### 9.2 `StreamingCodeBlock` (`widgets.py`)

- `complete()`: at the **beginning**, before Pygments syntax rendering, check `if self._lang == "mermaid" and self._mermaid_enabled:` → call `self._try_render_mermaid_async()` and `return` (skip normal syntax highlighting for mermaid source — user still sees the rendered image, and failure path keeps the already-appended code lines)
- Actually: keep syntax rendering for mermaid (user can see source while image loads); append mermaid check **after** existing processing: `if self._lang == "mermaid" and getattr(self, "_mermaid_enabled", True): self._try_render_mermaid_async()`
- `_mermaid_enabled` set from `app._mermaid_enabled` in `complete()` via `self.app._mermaid_enabled`
- `_try_render_mermaid_async()`: `@work(thread=True)` worker on `StreamingCodeBlock` (it IS a Widget); calls `render_mermaid("\n".join(self._code_lines))`; on result calls `self.app.call_from_thread(self._on_mermaid_rendered, path)`
- `_on_mermaid_rendered(path: Path | None)`: app-thread handler; if path not None: `self.parent.mount(InlineImage(image=path, max_rows=40), after=self)` (mount as sibling in parent — NOT `self.mount(..., after=self)` which would use the Textual anchor-resolution gotcha)

### 9.3 `hermes_cli/tui/math_renderer.py` (NEW)

- `MathRenderer` class: `render_block()`, `render_unicode()`, `_SYMBOL_TABLE`, helpers
- `render_mermaid()`: standalone function (no class needed)
- Module imported at top of `response_flow.py`; module-level singleton `_math_renderer = MathRenderer()`

### 9.4 `hermes_cli/config.py`

- Add `math`, `math_renderer`, `mermaid`, `math_dpi`, `math_max_rows` to `DEFAULT_CONFIG["display"]`

### 9.5 `cli.py`

- Read new config fields in `CliAgent.__init__` using `CLI_CONFIG["display"].get(...)` pattern (same as `inline_images`, `halfblock_dark_threshold` lines 1622–1627)
- Set `app._math_enabled: bool`, `app._math_renderer: str`, `app._mermaid_enabled: bool` as plain attrs on `HermesApp` (not reactive — no live toggle needed)
- `ResponseFlowEngine.__init__` reads these from `panel.app` and stores locally

---

## 10. Design Decisions

| Decision | Chosen | Rejected | Reason |
|---|---|---|---|
| Math rendering backend | `matplotlib.mathtext` | sympy+pdflatex, katex CLI, mathjax | matplotlib already a dep; no new required installs; covers ~90% of math expressions |
| Inline math display | Unicode symbol table | PNG image inline | Textual `CopyableRichLog` writes `rich.Text`; can't inject images mid-line |
| Block math widget | `MathBlockWidget` wrapping `InlineImage` | Extend `StreamingCodeBlock` | Clean separation; `StreamingCodeBlock` already handles fenced code |
| Mermaid rendering | `mmdc` CLI (subprocess) | Python mermaid-py library, selenium | mmdc is the canonical renderer; Python libs wrap it anyway; subprocess is already used in workspace tracker |
| Mermaid fallback | Keep syntax-highlighted code block | Remove/hide code block | User can still read the diagram source; preserves copyability |
| `$$` detection placement | Before fence detection in `process_line()` NORMAL block | After fence detection | `$$...$$` looks like a code fence to the existing regex; must check first |
| Single-line block math | `_BLOCK_MATH_ONELINE_RE` one-shot | State machine | `$$expr$$` on one line needs no state; inline state machine would add fragility |
| Math temp file cleanup | `InlineImage.on_unmount` deletes file | Cleanup on next session start | `on_unmount` is already used for Kitty ID deletion; same pattern, no new mechanism |

---

## 11. Implementation Plan

**Step 0 — Config scaffolding**
- Add `math`, `math_renderer`, `mermaid`, `math_dpi`, `math_max_rows` to `DEFAULT_CONFIG["display"]` in `config.py`
- Wire through `cli.py` to `HermesApp` attrs

**Step 1 — `math_renderer.py`**
- Implement `MathRenderer` class: `render_unicode()` with full `_SYMBOL_TABLE`, all substitution steps
- Implement `render_block()` using matplotlib.mathtext
- Implement `render_mermaid()` using mmdc/npx subprocess
- Unit-testable without TUI

**Step 2 — Inline math substitution in `ResponseFlowEngine`**
- Add `_apply_inline_math()` method
- Call it on every prose line before `write_with_source`
- Add `IN_MATH` state, `_math_lines`, `_math_env` fields

**Step 3 — Block math detection in `ResponseFlowEngine`**
- Add `_BLOCK_MATH_OPEN_RE`, `_BLOCK_MATH_CLOSE_RE`, `_BLOCK_MATH_ONELINE_RE` at module level
- In `process_line()` NORMAL block: add oneline check + open-delimiter check **before** existing `_FENCE_OPEN_RE` match
- Add `IN_MATH` state accumulation block in `process_line()`
- Implement `_flush_math_block()`: sync unicode path + async image path via `self._panel.app.run_worker` + `call_from_thread`
- Implement `_mount_math_widget()`: app-thread method, calls `self._panel._mount_nonprose_block(widget)`
- Add `IN_MATH` cleanup case to `flush()`: render accumulated `_math_lines` as unicode, reset state

**Step 4 — `MathBlockWidget`**
- Add `MathBlockWidget(Widget)` to `widgets.py`
- Label + `InlineImage` child, `max_rows` param
- CSS for padding/border

**Step 5 — Mermaid support in `StreamingCodeBlock`**
- Add `_try_render_mermaid_async()` worker
- Add `_on_mermaid_rendered()` app-thread callback
- Wire into `complete()` for `lang == "mermaid"`

**Step 6 — `hermes.tcss`**
- `MathBlockWidget` CSS: left border, label styling

**Step 7 — Tests**
- `tests/tui/test_math_renderer.py` (new) — 30 targeted tests (see §20)

---

## 12. Backward Compatibility

- **`display.math: off`**: All math detection disabled. No `$...$` substitution, no block math mounting. Existing prose rendering unchanged.
- **`display.mermaid: off`**: Mermaid fences render as syntax-highlighted code (current behavior).
- **`GraphicsCap.NONE`**: Block math renders as unicode approximation via `render_unicode()`. No image mounting.
- **No matplotlib**: `render_block()` returns `None` → `render_unicode()` fallback. Graceful.
- **No mmdc**: `render_mermaid()` returns `None` → code block kept as-is. Graceful.
- **Existing MEDIA: pipeline**: Unchanged. Matplotlib charts already captured and displayed.
- **False-positive guard**: `$100 off`, `$HOME`, shell variables not substituted (backslash/`^`/`_` guard).

---

## 13. Error Conditions

| Error | Detection | Handling |
|---|---|---|
| matplotlib fails to parse LaTeX | `render_block()` catches `Exception` | Returns `None` → `render_unicode()` fallback |
| matplotlib not installed | `ImportError` in `render_block()` | Returns `None` → unicode fallback |
| `mmdc` subprocess timeout (>15s) | `subprocess.TimeoutExpired` | Returns `None` → keep code block |
| `mmdc` returns non-zero exit | `result.returncode != 0` | Returns `None` → keep code block |
| Temp PNG file empty | `Path.stat().st_size == 0` check | Treat as failure |
| Worker thread crash in `_flush_math_block` | try/except in worker | Log, show unicode fallback |
| `InlineImage` mount fails | try/except in `_on_mermaid_rendered` | Silent — code block remains |
| Regex runaway on long line | `_INLINE_MATH_RE` has 120-char limit on content | Bounded — no catastrophic backtracking |
| Block math never closed (stream ends) | `flush()` / `watch_agent_running(False)` | Flush `_math_lines` as unicode, clear state |

---

## 14. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| `$` false positives in shell/code output | Medium | Low | Backslash/`^`/`_` guard; `IN_CODE` state bypasses inline math |
| `$$` collision with existing fence detection | Medium | High | `_BLOCK_MATH_ONELINE_RE` and `IN_MATH` state checked BEFORE `_FENCE_OPEN_RE` in `process_line()` NORMAL block |
| matplotlib.mathtext parse errors on complex LaTeX | High | Low | Graceful fallback to `render_unicode()` — always succeeds |
| mmdc subprocess blocking event loop | — | High | Worker thread enforced via `@work(thread=True)` |
| Large math PNG consuming terminal bandwidth | Low | Medium | `math_max_rows: 12` limits size; `math_dpi: 150` is reasonable |
| Mermaid `npx` slow first run (downloads package) | Medium | Medium | 15s timeout; fall back to code block; user can set `display.mermaid: off` |
| Symbol table misses uncommon LaTeX commands | High | Low | Unknown commands left as-is (raw LaTeX is still readable) |
| IN_MATH state never closed if close delimiter absent | Medium | Medium | `flush()` drains `_math_lines` as unicode — same as existing code fence flush |

---

## 15. State Changes

Fields added to `ResponseFlowEngine.__init__`:

| Field | Type | Default | Purpose |
|---|---|---|---|
| `_math_lines` | `list[str]` | `[]` | Accumulates lines between `$$` / `\[` open and close |
| `_math_env` | `str` | `""` | Records which delimiter opened the block (for validation) |
| `_math_enabled` | `bool` | `True` | Read from `panel.app._math_enabled` at init |
| `_math_renderer` | `str` | `"auto"` | Read from `panel.app._math_renderer` at init |
| `_mermaid_enabled` | `bool` | `True` | Read from `panel.app._mermaid_enabled` at init |

`_state` literal extended:
```python
Literal["NORMAL", "IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE", "IN_MATH"]
```

Fields added to `HermesApp` (plain attrs, not reactive):

| Attr | Type | Set from |
|---|---|---|
| `_math_enabled` | `bool` | `cli.py CLI_CONFIG["display"]["math"]` |
| `_math_renderer` | `str` | `cli.py CLI_CONFIG["display"]["math_renderer"]` |
| `_mermaid_enabled` | `bool` | `cli.py CLI_CONFIG["display"]["mermaid"]` |

---

## 16. Capabilities Required

No agent profile gating. All rendering is local TUI-side only — no tool calls, no external API calls. `mmdc` is an optional system binary; absence is graceful (returns None). matplotlib is already a required dep.

---

## 17. Cost Impact

Zero token overhead. All processing is client-side: regex detection on text already received, PIL/matplotlib rendering in worker threads, mmdc subprocess on local machine. No additional API calls are made.

---

## 18. Determinism Impact

None. Math rendering is a display transformation only — agent inputs and outputs are unchanged. The same LaTeX source always produces the same PNG (matplotlib is deterministic with fixed DPI). Unicode substitution is fully deterministic.

---

## 19. Files Changed

| File | Change |
|---|---|
| `hermes_cli/tui/math_renderer.py` | NEW — `MathRenderer`, `render_mermaid()`, `_SYMBOL_TABLE` |
| `hermes_cli/tui/response_flow.py` | Add `IN_MATH` state, block math detection, `_apply_inline_math`, `_flush_math_block` |
| `hermes_cli/tui/widgets.py` | Add `MathBlockWidget`; extend `StreamingCodeBlock.complete()` for mermaid; add `_try_render_mermaid_async` / `_on_mermaid_rendered` |
| `hermes_cli/tui/hermes.tcss` | `MathBlockWidget` CSS |
| `hermes_cli/config.py` | Add `math`, `math_renderer`, `mermaid`, `math_dpi`, `math_max_rows` to `DEFAULT_CONFIG["display"]` |
| `cli.py` | Read new config fields, set `app._math_enabled`, `app._math_renderer`, `app._mermaid_enabled` |
| `tests/tui/test_math_renderer.py` | NEW — 30 tests (see §20) |

---

## 20. Tests (30 targeted)

### MathRenderer unit (12)

1. `test_render_unicode_greek_letters` — `\alpha \beta \gamma` → `α β γ`
2. `test_render_unicode_operators` — `\sum \int \infty` → `∑ ∫ ∞`
3. `test_render_unicode_superscript_single` — `x^2` → `x²`
4. `test_render_unicode_subscript_single` — `x_n` → `xₙ`
5. `test_render_unicode_mathbb` — `\mathbb{R}` → `ℝ`
6. `test_render_unicode_unknown_commands_left_as_is` — `\unknowncmd` stays as-is
7. `test_render_unicode_frac` — `\frac{a}{b}` → `(a)/(b)`
8. `test_render_block_returns_path` — `matplotlib.mathtext` renders `E=mc^2`, returns `.png` path
9. `test_render_block_fallback_on_bad_latex` — malformed LaTeX returns `None` (no crash)
10. `test_render_block_file_is_png` — returned file has PNG magic bytes
11. `test_render_mermaid_no_mmdc` — `mmdc` absent → returns `None`
12. `test_render_mermaid_with_mock_mmdc` — mock subprocess success → returns PNG path

### Inline math substitution (6)

13. `test_inline_math_substitutes_backslash` — `$\alpha$` in prose → `α`
14. `test_inline_math_substitutes_caret` — `$x^2$` → `x²`
15. `test_inline_math_no_substitute_currency` — `$100 off` → unchanged
16. `test_inline_math_no_substitute_shell_var` — `$HOME` → unchanged
17. `test_inline_math_skipped_in_code_state` — `IN_CODE` lines not processed
18. `test_inline_math_off_config` — `display.math: off` → no substitution

### Block math detection (6)

19. `test_block_math_double_dollar_open_close` — `$$\n...\n$$` → `IN_MATH` → `MathBlockWidget` mounted
20. `test_block_math_backslash_bracket` — `\[\n...\n\]` → `IN_MATH` transition
21. `test_block_math_oneline` — `$$E=mc^2$$` single line → renders inline
22. `test_block_math_begin_equation` — `\begin{equation}...\end{equation}` → detected
23. `test_block_math_flush_unclosed` — `flush()` with open `IN_MATH` → unicode fallback, no crash
24. `test_block_math_before_fence_detection` — `$$` not misidentified as code fence

### Mermaid rendering (4)

25. `test_mermaid_lang_triggers_render` — `lang == "mermaid"` in `complete()` → worker dispatched
26. `test_mermaid_success_mounts_image` — successful render → `InlineImage` sibling mounted
27. `test_mermaid_failure_keeps_code_block` — render failure → code block unchanged
28. `test_mermaid_off_config` — `display.mermaid: off` → no render attempt

### Integration / config (2)

29. `test_config_math_off_disables_all` — `display.math: off` → no `IN_MATH` transitions, no inline substitution
30. `test_graphicscap_none_forces_unicode` — `GraphicsCap.NONE` → `render_block` not called, unicode used

---

## 21. Open Questions

1. **Multi-line inline math** — `$` at end of line with closing `$` on next: should this be treated as inline or block? Proposal: treat as block if no closing `$` on same line.
2. **Dark background math** — `matplotlib.mathtext` renders white text on transparent; looks correct on dark TUI backgrounds. On light backgrounds it's invisible. Add `math_text_color` config? Proposal: always white text with slight shadow; defer color config.
3. **Copy behavior** — when user presses `c` on a `MathBlockWidget`, should it copy the unicode approximation or the original LaTeX source? Proposal: copy original LaTeX (more useful for pasting elsewhere).
4. **`\begin{align}` multi-line** — collected as multi-line block math. Each line in `align` ends with `\\`. Render as single image (whole environment). Works with matplotlib.mathtext? Test needed.

---

## Interaction with Other Specs

**Dependencies in (this spec consumes):**

| Spec | What is used |
|---|---|
| kitty-graphics (implemented) | `GraphicsCap`, `get_caps()`, `InlineImage` widget, `InlineThumbnail` mount pattern |
| response-flow-chunk (implemented) | `ResponseFlowEngine` state machine structure, `_active_block`, `_state` literal, `flush()` pattern |

**Dependencies out (future specs may consume):**

| Spec | What they'll use |
|---|---|
| ReasoningPanel math (future) | `MathRenderer.render_unicode()` and `_apply_inline_math()` reusable for `ReasoningFlowEngine` |
| Citations/SourcesBar Phase B | `MathBlockWidget` CSS pattern (labeled content block above prose) |
