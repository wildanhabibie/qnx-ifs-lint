"""Command line: python -m qnxifslint [options] buildfile..."""
from __future__ import annotations
import argparse, sys
from . import __version__
from .parser import parse
from .checks import run_checks
from . import report

def main(argv=None):
    ap = argparse.ArgumentParser(prog="qnx-ifs-lint",
        description="Static checks for QNX SDP 8.0 mkifs buildfiles, before you build and boot.")
    ap.add_argument("buildfiles", nargs="+")
    ap.add_argument("-s", "--staging", action="append", default=[],
                    help="host directory with the binaries/libraries the image pulls in "
                         "(e.g. $QNX_TARGET/aarch64le); enables ELF arch and DT_NEEDED checks")
    ap.add_argument("-f", "--format", choices=["text", "json", "sarif", "mermaid"], default="text")
    ap.add_argument("--color", action="store_true")
    ap.add_argument("--werror", action="store_true", help="treat warnings as errors for the exit code")
    ap.add_argument("--version", action="version", version=f"qnx-ifs-lint {__version__}")
    a = ap.parse_args(argv)
    worst = 0
    for path in a.buildfiles:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                bf = parse(f.read(), path)
        except OSError as e:
            print(f"{path}: cannot read: {e}", file=sys.stderr); worst = 2; continue
        diags = run_checks(bf, a.staging or None)
        if a.format == "text":
            print(report.text(path, diags, a.color))
        elif a.format == "json":
            print(report.as_json(path, diags))
        elif a.format == "sarif":
            print(report.sarif(path, diags))
        else:
            print(report.mermaid(bf))
        if any(d.severity == "error" for d in diags) or (a.werror and diags):
            worst = max(worst, 1)
    return worst

if __name__ == "__main__":
    sys.exit(main())
