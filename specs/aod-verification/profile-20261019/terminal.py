"""Renew the existing AOD terminal procedures with separate evidence."""
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
if sys.argv[1] == "ptc":
    namespace = runpy.run_path(str(ROOT / "specs/ptc-verification/live_check.py"))
    main = namespace["main"]
    main.__globals__["OUT"] = OUT / "ptc"
    main()
else:
    script = Path.home() / ".hermes/tui-e2e-harness/ord_acceptance.py"
    source = script.read_text()
    original = "OUT = Path(__file__).parent / 'evidence' / 'ord-3' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')"
    assert original in source
    source = source.replace(original, "OUT = Path(os.environ['AOD_ORD_OUT'])")
    source = source.replace("OUT.mkdir(parents=True)", "OUT.mkdir(parents=True, exist_ok=True)")
    os.environ["AOD_ORD_OUT"] = str(OUT / "ord")
    exec(compile(source, str(script), "exec"), {"__file__": str(script), "__name__": "__main__"})
