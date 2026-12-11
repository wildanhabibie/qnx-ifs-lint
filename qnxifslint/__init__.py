"""qnx-ifs-lint: static checks for QNX SDP 8.0 mkifs buildfiles."""
__version__ = "0.1.0"
from .parser import parse, Buildfile, Entry, Diag  # noqa: F401
from .checks import run_checks  # noqa: F401

def lint_text(text, path="<buildfile>", staging=None):
    return run_checks(parse(text, path), staging)
