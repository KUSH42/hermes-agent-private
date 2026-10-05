#!/usr/bin/env python3
"""Regenerate `banner_logo` in each skin's DESIGN.md from a (word, font) assignment.

See `/home/xush/.hermes/2026-05-19-skin-banner-figlet-art-spec.md` for the full
spec. This script is a developer tool (not runtime); pyfiglet is a dev-time
dependency, pinned in `scripts/requirements-dev.txt`.

Run from repo root:
    python3 scripts/regen_skin_banners.py --dry-run        # diff only
    python3 scripts/regen_skin_banners.py --apply          # write
    python3 scripts/regen_skin_banners.py --skin hermes --apply
    python3 scripts/regen_skin_banners.py --design-root /tmp/skins --apply
"""
from __future__ import annotations

import argparse
import colorsys
import difflib
import re
import sys
from pathlib import Path
from typing import Iterable

import pyfiglet
import yaml

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
_DEFAULT_ASSIGNMENTS = _HERE / "skin_banner_assignments.yaml"
_DEFAULT_DESIGN_ROOT = _REPO_ROOT / "hermes_cli" / "skins"

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_BOLD_HEX_RE = re.compile(r"\[bold (#[0-9A-Fa-f]{6})\]")
_BANNER_BLOCK_RE = re.compile(
    r"(?ms)^(?P<head>  banner_logo: ).*?(?=^  banner_hero:)"
)

_WIDTH_CAP = 80
_HEIGHT_CAP = 8


def hsl_interp(hex_a: str, hex_b: str, t: float) -> str:
    """Linear interpolation in HSL between two #RRGGBB strings at fraction t∈[0,1].

    Each HLS channel interpolated linearly, converted back to RGB, rounded with
    built-in round() (banker's rounding) per channel. Output: uppercase '#RRGGBB'.
    """
    def hex_to_rgb01(h: str) -> tuple[float, float, float]:
        return (
            int(h[1:3], 16) / 255.0,
            int(h[3:5], 16) / 255.0,
            int(h[5:7], 16) / 255.0,
        )

    r_a, g_a, b_a = hex_to_rgb01(hex_a)
    r_b, g_b, b_b = hex_to_rgb01(hex_b)
    h_a, l_a, s_a = colorsys.rgb_to_hls(r_a, g_a, b_a)
    h_b, l_b, s_b = colorsys.rgb_to_hls(r_b, g_b, b_b)
    h = h_a + (h_b - h_a) * t
    l = l_a + (l_b - l_a) * t
    s = s_a + (s_b - s_a) * t
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return "#{:02X}{:02X}{:02X}".format(round(r * 255), round(g * 255), round(b * 255))


def extract_existing_stops(banner_logo: str) -> list[str]:
    """Return ordered list of unique '#RRGGBB' stops from existing banner_logo.

    Reads [bold #xxxxxx] markup; preserves first-appearance order. Empty list if
    the value contains no such markup (e.g. matrix's monochrome raw ASCII).
    """
    seen: list[str] = []
    for m in _BOLD_HEX_RE.finditer(banner_logo):
        c = m.group(1).upper()
        if c not in seen:
            seen.append(c)
    return seen


def derive_gradient_stops(
    row_count: int,
    source_stops: list[str],
    gradient_override: list[str] | None,
) -> list[str]:
    """Compute final hex stop list (one per generated row) per the spec's rules.

    Inputs come from the assignments YAML — NOT from the current banner_logo
    file content. This is what makes the operation idempotent.

    Rules (matches spec SBF-1 "Color gradient rules"):
      * 6 source_stops, rows == 6 → one-to-one.
      * 6 source_stops, rows < 6  → drop dim end (use stops[0..N-1]).
      * 6 source_stops, rows == 8 → HSL-interpolate midpoints between stops
        2-3 and 3-4 → [s0, s1, s2, mid(s2,s3), s3, mid(s3,s4), s4, s5].
      * gradient_override [bright, dim] → interpolate N stops between endpoints.
    """
    if gradient_override is not None:
        if source_stops:
            raise ValueError(
                "gradient_override set on a skin that also has source_stops"
            )
        if len(gradient_override) != 2:
            raise ValueError(
                f"gradient_override must be exactly 2 elements, got {len(gradient_override)}"
            )
        brightest, dimmest = (c.upper() for c in gradient_override)
        if row_count == 1:
            return [brightest]
        return [
            hsl_interp(brightest, dimmest, i / (row_count - 1))
            for i in range(row_count)
        ]
    if len(source_stops) != 6:
        raise ValueError(
            f"skin without gradient_override must have 6 source_stops, got {len(source_stops)}"
        )
    s = [c.upper() for c in source_stops]
    if row_count == 6:
        return s
    if row_count < 6:
        return s[:row_count]
    if row_count == 8:
        return [s[0], s[1], s[2], hsl_interp(s[2], s[3], 0.5),
                s[3], hsl_interp(s[3], s[4], 0.5), s[4], s[5]]
    raise ValueError(
        f"unsupported row_count {row_count} for skin with source_stops "
        f"(only 4, 5, 6, or 8 supported)"
    )


def render_glyph_rows(word: str, font: str) -> list[str]:
    """Render via pyfiglet, strip trailing whitespace, drop blank leading/trailing rows.

    Returns list of non-empty glyph rows. Raises ValueError on width/height violation.
    """
    try:
        fig = pyfiglet.Figlet(font=font, width=200)
    except pyfiglet.FontNotFound as exc:
        raise ValueError(f"pyfiglet font not found: {font!r}") from exc
    raw = fig.renderText(word)
    rows = [r.rstrip() for r in raw.split("\n")]
    while rows and not rows[0].strip():
        rows.pop(0)
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows:
        raise ValueError(f"pyfiglet returned no rows for word={word!r} font={font!r}")
    max_w = max(len(r) for r in rows)
    if max_w > _WIDTH_CAP:
        raise ValueError(
            f"rendered glyph width {max_w} exceeds cap {_WIDTH_CAP} "
            f"for word={word!r} font={font!r}"
        )
    if len(rows) > _HEIGHT_CAP:
        raise ValueError(
            f"rendered glyph height {len(rows)} exceeds cap {_HEIGHT_CAP} "
            f"for word={word!r} font={font!r}"
        )
    # Sanity: every row must have content after rstrip (no all-whitespace rows
    # in the middle of the block).
    for i, r in enumerate(rows):
        if not r.strip():
            raise ValueError(
                f"blank middle row at index {i} for word={word!r} font={font!r}"
            )
    return rows


def format_banner_value(rows: list[str], stops: list[str]) -> str:
    """Build the YAML single-quoted scalar VALUE for banner_logo (no key prefix).

    Mirrors the existing scalar shape across the 10 ANSI-Shadow skins:
        '[bold #FFD700]ROW1[/]

            [bold #FFBF00]ROW2[/]

            ...
            '
    The first row is on the same line as the opening quote; subsequent rows
    are indented 4 spaces and separated by a blank line. The closing quote sits
    on its own indented line. YAML parses this as
    "[bold ...]ROW1[/]\n\n[bold ...]ROW2[/]\n\n...\n".
    """
    if len(rows) != len(stops):
        raise ValueError(
            f"row/stop count mismatch: {len(rows)} rows vs {len(stops)} stops"
        )
    lines: list[str] = []
    for i, (row, stop) in enumerate(zip(rows, stops)):
        marked = f"[bold {stop}]{row}[/]"
        # YAML single-quoted scalar: only "'" needs escaping (as "''").
        marked_yaml_safe = marked.replace("'", "''")
        if i == 0:
            lines.append(f"'{marked_yaml_safe}")
        else:
            lines.append(f"    {marked_yaml_safe}")
    # Trailing blank line then indented closing quote (matches existing skins).
    lines.append("    '")
    # Interleave a blank line between each glyph row (NOT between final row
    # and the closing quote — that pair already has its own blank above).
    out: list[str] = []
    for i, line in enumerate(lines):
        out.append(line)
        if i < len(lines) - 1:
            out.append("")
    return "\n".join(out) + "\n"


def regen_skin(
    design_md_path: Path,
    word: str,
    font: str,
    source_stops: list[str] | None,
    gradient_override: list[str] | None,
) -> tuple[str, str]:
    """Return (original_text, regenerated_text) for the DESIGN.md.

    Does not write to disk. Source-of-truth for the gradient is the YAML
    assignments file (source_stops / gradient_override), not the current
    banner_logo value in the file — this is what makes the operation idempotent.
    """
    if not design_md_path.is_file():
        raise FileNotFoundError(f"DESIGN.md missing: {design_md_path}")
    original = design_md_path.read_text(encoding="utf-8")

    block_match = _BANNER_BLOCK_RE.search(original)
    if not block_match:
        raise ValueError(
            f"could not locate banner_logo block in {design_md_path} "
            "(expected '  banner_logo: ...' followed by '  banner_hero:')"
        )

    rows = render_glyph_rows(word, font)
    stops = derive_gradient_stops(len(rows), source_stops or [], gradient_override)
    new_value_text = format_banner_value(rows, stops)

    replacement = block_match.group("head") + new_value_text
    regenerated = (
        original[: block_match.start()]
        + replacement
        + original[block_match.end():]
    )
    return original, regenerated


def load_assignments(path: Path) -> dict[str, dict]:
    """Load + validate skin_banner_assignments.yaml. Hard-fails on schema breach."""
    if not path.is_file():
        raise FileNotFoundError(f"assignments YAML missing: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: top-level must be a mapping")
    allowed_keys = {"word", "font", "source_stops", "gradient_override"}
    for skin, entry in raw.items():
        if not isinstance(entry, dict):
            raise ValueError(f"{path}: entry {skin!r} must be a mapping")
        unknown = set(entry.keys()) - allowed_keys
        if unknown:
            raise ValueError(f"{path}: entry {skin!r} has unknown keys: {sorted(unknown)}")
        if not isinstance(entry.get("word"), str) or not entry["word"]:
            raise ValueError(f"{path}: entry {skin!r} missing/empty 'word'")
        if not isinstance(entry.get("font"), str) or not entry["font"]:
            raise ValueError(f"{path}: entry {skin!r} missing/empty 'font'")
        ss = entry.get("source_stops")
        ov = entry.get("gradient_override")
        if ss is not None and ov is not None:
            raise ValueError(
                f"{path}: entry {skin!r}: source_stops and gradient_override are mutually exclusive"
            )
        if ss is None and ov is None:
            raise ValueError(
                f"{path}: entry {skin!r}: must specify either source_stops (6 hex) or gradient_override (2 hex)"
            )
        if ss is not None:
            if not isinstance(ss, list) or len(ss) != 6:
                raise ValueError(
                    f"{path}: entry {skin!r}: source_stops must be a 6-element list"
                )
            for c in ss:
                if not isinstance(c, str) or not _HEX_RE.match(c):
                    raise ValueError(
                        f"{path}: entry {skin!r}: source_stops hex invalid: {c!r}"
                    )
        if ov is not None:
            if not isinstance(ov, list) or len(ov) != 2:
                raise ValueError(
                    f"{path}: entry {skin!r}: gradient_override must be a 2-element list"
                )
            for c in ov:
                if not isinstance(c, str) or not _HEX_RE.match(c):
                    raise ValueError(
                        f"{path}: entry {skin!r}: gradient_override hex invalid: {c!r}"
                    )
    return raw


def process_skin(
    skin: str,
    entry: dict,
    design_root: Path,
    apply: bool,
) -> tuple[bool, str]:
    """Process one skin. Returns (changed, diff_text)."""
    design_md = design_root / skin / "DESIGN.md"
    if not design_md.is_file():
        raise FileNotFoundError(f"skin {skin!r}: DESIGN.md not found at {design_md}")
    original, regenerated = regen_skin(
        design_md,
        entry["word"],
        entry["font"],
        entry.get("source_stops"),
        entry.get("gradient_override"),
    )
    if original == regenerated:
        return False, ""
    diff = "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            regenerated.splitlines(keepends=True),
            fromfile=str(design_md),
            tofile=str(design_md) + " (regenerated)",
        )
    )
    if apply:
        design_md.write_text(regenerated, encoding="utf-8")
        # Post-write validation (spec SBF-1 step 6).
        try:
            from hermes_cli.tui.skin_loader import load_skin_full  # type: ignore
            load_skin_full(design_md)
        except Exception as exc:
            # Restore on failure.
            design_md.write_text(original, encoding="utf-8")
            raise RuntimeError(
                f"skin {skin!r}: post-write load_skin_full failed: {exc}"
            ) from exc
        # Per-row regex check (catches malformed Rich markup tags).
        new_fm = yaml.safe_load(
            re.match(r"---\n(.*?)\n---\n", regenerated, re.DOTALL).group(1)
        ) or {}
        new_value = new_fm["x-hermes"]["banner_logo"]
        row_re = re.compile(r"^\[bold #[0-9A-Fa-f]{6}\].*\[/\]$")
        for row in new_value.split("\n"):
            if row.strip() == "":
                continue
            if not row_re.match(row.rstrip()):
                design_md.write_text(original, encoding="utf-8")
                raise RuntimeError(
                    f"skin {skin!r}: row failed Rich-markup regex: {row!r}"
                )
    return True, diff


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--apply", action="store_true",
                   help="write changes to DESIGN.md files (default: dry-run)")
    p.add_argument("--dry-run", action="store_true",
                   help="print diff, no writes (default behavior; flag kept for clarity)")
    p.add_argument("--skin", default=None,
                   help="regenerate only this skin (must be in assignments YAML)")
    p.add_argument("--design-root", default=str(_DEFAULT_DESIGN_ROOT),
                   help=f"override skin search root (default: {_DEFAULT_DESIGN_ROOT})")
    p.add_argument("--assignments", default=str(_DEFAULT_ASSIGNMENTS),
                   help=f"override assignments YAML path (default: {_DEFAULT_ASSIGNMENTS})")
    args = p.parse_args(argv)

    design_root = Path(args.design_root).resolve()
    assignments_path = Path(args.assignments).resolve()

    try:
        assignments = load_assignments(assignments_path)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.skin is not None:
        if args.skin not in assignments:
            print(f"error: skin {args.skin!r} not in {assignments_path}", file=sys.stderr)
            return 2
        targets: Iterable[tuple[str, dict]] = [(args.skin, assignments[args.skin])]
    else:
        targets = list(assignments.items())

    any_change = False
    for skin, entry in targets:
        try:
            changed, diff = process_skin(skin, entry, design_root, apply=args.apply)
        except (ValueError, FileNotFoundError, RuntimeError) as exc:
            print(f"error processing {skin!r}: {exc}", file=sys.stderr)
            return 3
        if changed:
            any_change = True
            sys.stdout.write(diff)
    if not any_change:
        print("# no changes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
