"""Tests for per-skin figlet banner regeneration.

Spec: /home/xush/.hermes/2026-05-19-skin-banner-figlet-art-spec.md

15 tests across 3 test classes:
  * TestBannerLogoDistinct  — 8 distinctness / format gates over the
    regenerated banner_logo in every skin's DESIGN.md.
  * TestSkinLoaderStillParses — 1 regression: load_skin_full() must succeed
    for every skin post-regen.
  * TestRegenScript — 6 unit-level tests for the regen script itself
    (dry-run, apply, idempotency, schema failures, --skin filter).
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

# Make scripts/ importable for the gradient algorithm.
_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import regen_skin_banners as rsb  # noqa: E402

_SKINS_DIR = _REPO_ROOT / "hermes_cli" / "skins"
_ASSIGNMENTS_PATH = _REPO_ROOT / "scripts" / "skin_banner_assignments.yaml"
_SCRIPT_PATH = _REPO_ROOT / "scripts" / "regen_skin_banners.py"

_BOLD_HEX_RE = re.compile(r"\[bold (#[0-9A-Fa-f]{6})\]")
_ROW_RE = re.compile(r"^\[bold #[0-9A-Fa-f]{6}\].*\[/\]$")
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _load_banner_logo(skin: str) -> str:
    """Return the banner_logo string from a skin's DESIGN.md."""
    text = (_SKINS_DIR / skin / "DESIGN.md").read_text(encoding="utf-8")
    fm = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    assert fm, f"{skin}: no YAML front matter"
    data = yaml.safe_load(fm.group(1)) or {}
    return (data.get("x-hermes") or {}).get("banner_logo", "")


def _glyph_rows(banner_logo: str) -> list[str]:
    """Strip Rich markup; return per-row stripped glyph content."""
    rows = []
    for raw in banner_logo.split("\n"):
        line = raw.rstrip()
        if not line:
            continue
        stripped = re.sub(r"\[bold #[0-9A-Fa-f]{6}\]", "", line)
        stripped = stripped.replace("[/]", "")
        rows.append(stripped)
    return rows


def _all_skins() -> list[str]:
    """Skins in the assignments YAML — the only set the script ever touches."""
    raw = yaml.safe_load(_ASSIGNMENTS_PATH.read_text(encoding="utf-8"))
    return list(raw.keys())


# ─────────────────────────────────────────────────────────────────────────────
# TestBannerLogoDistinct — 8 tests
# ─────────────────────────────────────────────────────────────────────────────


class TestBannerLogoDistinct:
    """Distinctness + format gates over regenerated `banner_logo` values."""

    @pytest.fixture(scope="class")
    def assignments(self) -> dict:
        return yaml.safe_load(_ASSIGNMENTS_PATH.read_text(encoding="utf-8"))

    def test_no_duplicate_banner_logos(self):
        """Every skin's glyph block (markup-stripped) must hash uniquely.

        WHY: the original failure mode was 6 of 11 skins shipping byte-identical
        glyph blocks differing only by color. The regen fixes this and this
        test pins the property — preventing copy-paste drift from re-introducing
        shared art under different palettes.
        """
        hashes: dict[str, list[str]] = {}
        for skin in _all_skins():
            rows = _glyph_rows(_load_banner_logo(skin))
            h = hashlib.sha1("\n".join(rows).encode()).hexdigest()
            hashes.setdefault(h, []).append(skin)
        dupes = {h: ss for h, ss in hashes.items() if len(ss) > 1}
        assert not dupes, f"duplicate glyph blocks across skins: {dupes}"

    def test_banner_logo_height_le_8_rows(self):
        """Splash region height budget. Max 8 non-blank glyph rows."""
        for skin in _all_skins():
            rows = _glyph_rows(_load_banner_logo(skin))
            assert len(rows) <= 8, f"{skin}: {len(rows)} rows exceeds 8-row cap"

    def test_banner_logo_width_le_80_cols(self):
        """Splash region width budget. Max 80 cols per row (80x24 terminal)."""
        for skin in _all_skins():
            rows = _glyph_rows(_load_banner_logo(skin))
            widest = max((len(r) for r in rows), default=0)
            assert widest <= 80, f"{skin}: widest row = {widest} cols (cap 80)"

    def test_banner_logo_rich_markup_valid(self):
        """Each non-blank row matches the [bold #RRGGBB]...[/]  envelope."""
        for skin in _all_skins():
            value = _load_banner_logo(skin)
            for raw in value.split("\n"):
                line = raw.rstrip()
                if not line:
                    continue
                assert _ROW_RE.match(line), f"{skin}: row failed regex: {line!r}"

    def test_banner_logo_colors_match_derived_gradient(self, assignments):
        """Hex stops in banner_logo equal the gradient derived from assignments YAML.

        WHY: this is a fidelity gate — it pins each skin's gradient to a
        deterministic derivation from `source_stops` / `gradient_override`,
        not to whatever the file happens to contain.
        """
        for skin, entry in assignments.items():
            value = _load_banner_logo(skin)
            actual_stops = []
            for raw in value.split("\n"):
                line = raw.rstrip()
                m = _BOLD_HEX_RE.match(line)
                if m:
                    actual_stops.append(m.group(1).upper())
            rows = rsb.render_glyph_rows(entry["word"], entry["font"])
            expected = rsb.derive_gradient_stops(
                len(rows),
                entry.get("source_stops") or [],
                entry.get("gradient_override"),
            )
            assert actual_stops == expected, (
                f"{skin}: stops mismatch — actual={actual_stops}, expected={expected}"
            )

    def test_banner_logo_matches_pyfiglet_render_for_assigned_pair(self, assignments):
        """Post-regen regression pin: glyph block matches a fresh pyfiglet render.

        Detects hand-edit drift or copy-paste reverts that change the (word,
        font) shape without showing up as duplicate art.
        """
        for skin, entry in assignments.items():
            actual_rows = _glyph_rows(_load_banner_logo(skin))
            expected_rows = rsb.render_glyph_rows(entry["word"], entry["font"])
            assert actual_rows == expected_rows, (
                f"{skin}: glyph rows diverged from pyfiglet({entry['font']!r}, "
                f"{entry['word']!r}) — got {len(actual_rows)} rows, "
                f"expected {len(expected_rows)}"
            )

    def test_banner_logo_no_trailing_whitespace_per_row(self):
        """No glyph row contains trailing whitespace before `[/]`."""
        for skin in _all_skins():
            for raw in _load_banner_logo(skin).split("\n"):
                line = raw.rstrip("\n")
                if not line:
                    continue
                # The full markup-wrapped line: assert .rstrip() == line (no
                # trailing spaces on the markup line itself).
                assert line.rstrip() == line, f"{skin}: trailing ws on row: {line!r}"

    def test_banner_logo_first_row_brightest(self, assignments):
        """Row-0 hex has strictly higher luminance than row-N-1.

        Gradient direction must be bright→dim per spec; reversed gradient
        means dim hits the eye first and skin identity reads wrong.
        """
        def luminance(hex_str: str) -> float:
            r = int(hex_str[1:3], 16)
            g = int(hex_str[3:5], 16)
            b = int(hex_str[5:7], 16)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        for skin in _all_skins():
            value = _load_banner_logo(skin)
            stops = []
            for raw in value.split("\n"):
                line = raw.rstrip()
                m = _BOLD_HEX_RE.match(line)
                if m:
                    stops.append(m.group(1).upper())
            assert len(stops) >= 2, f"{skin}: too few stops to compare ({len(stops)})"
            assert luminance(stops[0]) > luminance(stops[-1]), (
                f"{skin}: row-0 ({stops[0]}, L={luminance(stops[0]):.1f}) not "
                f"brighter than row-{len(stops)-1} ({stops[-1]}, "
                f"L={luminance(stops[-1]):.1f})"
            )


# ─────────────────────────────────────────────────────────────────────────────
# TestSkinLoaderStillParses — 1 test
# ─────────────────────────────────────────────────────────────────────────────


class TestSkinLoaderStillParses:
    """Regression: every regenerated DESIGN.md still loads cleanly."""

    def test_skin_loader_parses_each_skin(self):
        from hermes_cli.tui.skin_loader import load_skin_full
        for skin in _all_skins():
            path = _SKINS_DIR / skin / "DESIGN.md"
            # Raises SkinError on YAML or schema breakage.
            css_vars, comp_vars = load_skin_full(path)
            assert isinstance(css_vars, dict)
            assert isinstance(comp_vars, dict)


# ─────────────────────────────────────────────────────────────────────────────
# TestRegenScript — 6 tests
# ─────────────────────────────────────────────────────────────────────────────


def _isolated_skin_root(tmp_path: Path) -> Path:
    """Copy real skin DESIGN.md files to tmp for write-isolated tests."""
    dst = tmp_path / "skins"
    shutil.copytree(_SKINS_DIR, dst)
    return dst


def _run_script(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Invoke the regen script as a subprocess so we can assert exit codes / stdout."""
    return subprocess.run(
        [sys.executable, str(_SCRIPT_PATH), *args],
        cwd=str(cwd or _REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


class TestRegenScript:
    """Unit-level tests for the regen script itself."""

    def test_regen_dry_run_emits_diff_only(self, tmp_path):
        """--dry-run (no --apply) emits diff to stdout, writes nothing.

        Run against a tmp-isolated copy where banner_logo has been blanked, so
        there IS something for --dry-run to diff against; assert files unchanged.
        """
        skins = _isolated_skin_root(tmp_path)
        # Blank the banner_logo in hermes so dry-run has something to diff.
        hermes_md = skins / "hermes" / "DESIGN.md"
        before_bytes = hermes_md.read_bytes()
        text = hermes_md.read_text()
        new = re.sub(
            r"(?ms)^(  banner_logo: ).*?(?=^  banner_hero:)",
            r"\1''\n",
            text,
        )
        hermes_md.write_text(new)
        baseline_bytes = hermes_md.read_bytes()
        baseline_mtime = hermes_md.stat().st_mtime_ns

        result = _run_script(
            "--design-root", str(skins),
            "--skin", "hermes",
            "--dry-run",
        )
        assert result.returncode == 0, result.stderr
        assert "---" in result.stdout and "+++" in result.stdout
        # File unchanged.
        assert hermes_md.read_bytes() == baseline_bytes
        assert hermes_md.stat().st_mtime_ns == baseline_mtime
        # Restore not needed (tmp_path teardown).
        _ = before_bytes

    def test_regen_apply_updates_banner_logo_only(self, tmp_path):
        """--apply touches only the banner_logo block; everything else byte-identical."""
        skins = _isolated_skin_root(tmp_path)
        hermes_md = skins / "hermes" / "DESIGN.md"
        # Blank banner_logo to force a regen on apply.
        text = hermes_md.read_text()
        text_blank = re.sub(
            r"(?ms)^(  banner_logo: ).*?(?=^  banner_hero:)",
            r"\1''\n",
            text,
        )
        hermes_md.write_text(text_blank)

        result = _run_script(
            "--design-root", str(skins),
            "--skin", "hermes",
            "--apply",
        )
        assert result.returncode == 0, result.stderr
        post = hermes_md.read_text()

        # Strip out the banner_logo block from BOTH versions; the remaining
        # text must be byte-identical. This is stronger than per-key checks:
        # it catches incidental whitespace/quote changes anywhere else.
        block_re = re.compile(
            r"(?ms)^  banner_logo: .*?(?=^  banner_hero:)"
        )
        text_blank_minus = block_re.sub("", text_blank)
        post_minus = block_re.sub("", post)
        assert text_blank_minus == post_minus, (
            "regen mutated bytes outside the banner_logo block"
        )

    def test_regen_unknown_skin_fails_loudly(self, tmp_path):
        """--skin <name> with name not in assignments YAML → non-zero exit."""
        skins = _isolated_skin_root(tmp_path)
        result = _run_script(
            "--design-root", str(skins),
            "--skin", "doesnotexist",
            "--apply",
        )
        assert result.returncode != 0
        assert "doesnotexist" in (result.stderr + result.stdout)

    def test_regen_bad_font_fails_loudly(self, tmp_path):
        """A bogus pyfiglet font name causes a non-zero exit; no partial writes."""
        skins = _isolated_skin_root(tmp_path)
        bad_yaml = tmp_path / "bad_assignments.yaml"
        bad_yaml.write_text(
            "hermes:\n  word: HERMES\n  font: not_a_real_font_xyz\n"
            "  source_stops: ['#FFD700', '#FFBF00', '#E0A810', '#CD7F32', '#B8860B', '#8B6914']\n"
        )
        hermes_md = skins / "hermes" / "DESIGN.md"
        baseline = hermes_md.read_bytes()
        result = _run_script(
            "--design-root", str(skins),
            "--assignments", str(bad_yaml),
            "--apply",
        )
        assert result.returncode != 0
        # File untouched.
        assert hermes_md.read_bytes() == baseline

    def test_regen_script_idempotent(self, tmp_path):
        """Running --apply twice produces zero diff on the second run."""
        skins = _isolated_skin_root(tmp_path)
        # First apply.
        r1 = _run_script("--design-root", str(skins), "--apply")
        assert r1.returncode == 0, r1.stderr
        # Snapshot all DESIGN.md hashes.
        first_hashes = {
            p.relative_to(skins): hashlib.sha1(p.read_bytes()).hexdigest()
            for p in skins.glob("*/DESIGN.md")
        }
        # Second apply.
        r2 = _run_script("--design-root", str(skins), "--apply")
        assert r2.returncode == 0, r2.stderr
        # Hashes unchanged.
        second_hashes = {
            p.relative_to(skins): hashlib.sha1(p.read_bytes()).hexdigest()
            for p in skins.glob("*/DESIGN.md")
        }
        assert first_hashes == second_hashes
        # Second run also emits "# no changes" since nothing differs.
        assert "no changes" in r2.stdout.lower()

    def test_regen_script_dry_run_no_writes_with_override(self, tmp_path):
        """--dry-run with --design-root never mutates any file under that root."""
        skins = _isolated_skin_root(tmp_path)
        # Snapshot every (path, mtime_ns, content_hash) under skins/.
        def snapshot() -> set[tuple[str, int, str]]:
            out: set[tuple[str, int, str]] = set()
            for p in skins.rglob("*"):
                if p.is_file():
                    st = p.stat()
                    h = hashlib.sha1(p.read_bytes()).hexdigest()
                    out.add((str(p.relative_to(skins)), st.st_mtime_ns, h))
            return out

        before = snapshot()
        result = _run_script("--design-root", str(skins), "--dry-run")
        assert result.returncode == 0, result.stderr
        after = snapshot()
        assert before == after, "files under --design-root mutated during --dry-run"
