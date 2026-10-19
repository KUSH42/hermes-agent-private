# Native theme cache contract probe

This report records a local compatibility probe on 2026-10-20. It does not
prove Hermes application acceptance or authorize implementation.

## Scope and environment

The source revision is `bbe1443d54146574a1aeb7a9cb07ea5dc0a03053` plus the
palette, styling, delta, index, and this report's document changes. The host
is Linux x86_64. Local commands report `bat 0.26.1 (979ba22)` and
`delta 0.20.1`. Both executables come from PATH; no managed pin is claimed.
The probe creates a private temporary directory and removes it on exit.
Only synthetic source text enters the children. No widget or user cache is read.

## Observed results

The final procedure below passes all four assertions: bat compiles the private
cache; both tools discover the generated theme; both emit keyword RGB
`18,52,86`; and delta emits only SGR escapes while preserving the complete
fixture diff. The compiled directory contains `metadata.yaml`,
`syntaxes.bin`, and `themes.bin`. Hermes must treat these as bat-owned assets,
not a binary format it generates.

Earlier probe failures inform the specified procedure:

- `bat --no-config cache --build ...` exits 2 with
  `error: unexpected argument '--build' found`. A private empty configuration
  file and the `bat cache --build` form work.
- A working directory containing a child named `cache` produces the same
  parsing failure. Use `source/` as the working directory.
- `BAT_CACHE_PATH` alone lets bat find the theme, but delta uses bundled colors.
  Setting child-only `XDG_CACHE_HOME` to the parent of `cache/bat` fixes lookup.
- Delta's default diff backgrounds emit `ESC [ 0 K`, outside NT-T's allowlist.
  Foreground-only style arguments remove those controls. The allowlist remains
  unchanged.

These probes are not full-suite runs. Baseline, individual pytest, and final
pytest runs are skipped because no application code or test changes occur.
Application lifecycle, all SYN-N1 mappings, managed releases, registry child
environments, cancellation containment, and real-terminal behavior remain
unverified.

## Reproduction procedure

Run this isolated procedure with the recorded local versions. The 20-second
timeout applies only to this probe; production uses the registry's owned limits.
The SGR regex checks this fixed fixture only; it is not the production validator.

```bash
python3 - <<'PY'
import os, pathlib, plistlib, re, shutil, subprocess, tempfile
bat, delta = shutil.which('bat'), shutil.which('delta')
with tempfile.TemporaryDirectory(prefix='hermes-theme-contract-') as root:
    root = pathlib.Path(root)
    source, cache_home = root / 'source', root / 'cache'
    cache = cache_home / 'bat'
    (source / 'themes').mkdir(parents=True)
    cache.mkdir(parents=True)
    (source / 'empty-config').write_text('')
    name = 'hermes-contract-fixture'
    theme = {'name': name, 'settings': [
        {'settings': {'foreground': '#D0D1D2', 'background': '#101112'}},
        {'scope': 'keyword', 'settings': {'foreground': '#123456'}},
        {'scope': 'string', 'settings': {'foreground': '#789ABC'}},
    ]}
    (source / 'themes' / f'{name}.tmTheme').write_bytes(plistlib.dumps(theme))
    env = {k: v for k, v in os.environ.items() if not k.startswith(('BAT_', 'DELTA_', 'GIT_CONFIG')) and k not in ('PAGER', 'COLORTERM', 'NO_COLOR', 'FORCE_COLOR')}
    env.update(BAT_CONFIG_DIR=str(source), BAT_CONFIG_PATH=str(source / 'empty-config'), BAT_CACHE_PATH=str(cache), XDG_CACHE_HOME=str(cache_home), COLORTERM='truecolor')
    def run(argv, data=None):
        result = subprocess.run(argv, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=source, timeout=20)
        if result.returncode:
            raise RuntimeError(f'exit {result.returncode}: {result.stderr.decode()}')
        return result.stdout
    run([bat, 'cache', '--build', '--source', str(source), '--target', str(cache)])
    assert name in run([bat, '--list-themes', '--color=never']).decode().splitlines()
    assert name in run([delta, '--list-syntax-themes', '--no-gitconfig', '--paging=never', '--detect-dark-light=never']).decode()
    bat_out = run([bat, '--theme', name, '--language=Python', '--color=always', '--paging=never', '--style=plain', '--tabs=0'], b'if True:\n    print("native")\n')
    assert b'38;2;18;52;86m' in bat_out
    diff = b'diff --git a/sample.py b/sample.py\n--- a/sample.py\n+++ b/sample.py\n@@ -1 +1 @@\n-if False: print("old")\n+if True: print("new")\n'
    argv = [delta, '--color-only', '--paging=never', '--no-gitconfig', '--true-color=always', '--detect-dark-light=never', '--max-line-length=0', '--syntax-theme', name, '--tabs=0', '--minus-style=syntax', '--plus-style=syntax', '--zero-style=syntax', '--minus-emph-style=syntax', '--plus-emph-style=syntax']
    output = run(argv, diff)
    assert b'38;2;18;52;86m' in output, repr(output)
    plain = re.sub(rb'\x1b\[[0-9;]*m', b'', output)
    assert b'\x1b' not in plain, repr(plain)
    assert plain == diff
    print('PASS: bat 0.26.1 private cache build and theme discovery')
    print('PASS: delta 0.20.1 discovers the theme through child XDG_CACHE_HOME')
    print('PASS: both consumers emit fixture keyword RGB 18,52,86')
    print('PASS: delta foreground-only output contains SGR only and preserves the complete diff')
    print('Cache assets:', ', '.join(sorted(p.name for p in cache.iterdir())))
    print('Not verified: application lifecycle, managed pins, registry environment adapter, PTY')
PY
```

## Upstream contracts

The [bat CLI source](https://github.com/sharkdp/bat/blob/v0.26.1/src/bin/bat/clap_app.rs)
defines cache source/target options and the working-directory condition.
Delta's [asset loader](https://github.com/dandavison/delta/blob/0.20.1/src/utils/bat/assets.rs)
and [cache directory resolver](https://github.com/dandavison/delta/blob/0.20.1/src/utils/bat/dirs.rs)
define its cache lookup and bundled-asset fallback. The
[bat theme documentation](https://github.com/sharkdp/bat/blob/v0.26.1/README.md#adding-new-themes)
defines compilation and discovery. These sources explain the probe results;
local evidence does not adopt delta as a managed binary.
