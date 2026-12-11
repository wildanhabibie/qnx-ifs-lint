"""Output formats: text, JSON, SARIF 2.1.0 and a Mermaid boot graph."""
from __future__ import annotations
import json
from dataclasses import asdict
from . import __version__

COLORS = {"error": "\033[31m", "warning": "\033[33m", "info": "\033[36m"}

def text(path, diags, color=False):
    out = []
    for d in diags:
        sev = d.severity
        if color:
            sev = f"{COLORS.get(sev, '')}{sev}\033[0m"
        out.append(f"{path}:{d.line}: {sev}: {d.message} [{d.rule}]")
        if d.hint:
            out.append(f"    hint: {d.hint}")
    e = sum(d.severity == "error" for d in diags)
    w = sum(d.severity == "warning" for d in diags)
    out.append(f"{path}: {e} error(s), {w} warning(s)")
    return "\n".join(out)

def as_json(path, diags):
    return json.dumps({"file": path, "diagnostics": [asdict(d) for d in diags]}, indent=2)

def sarif(path, diags):
    rules = sorted({d.rule for d in diags})
    level = {"error": "error", "warning": "warning", "info": "note"}
    doc = {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [{
            "tool": {"driver": {"name": "qnx-ifs-lint", "version": __version__,
                                 "rules": [{"id": r} for r in rules]}},
            "results": [{
                "ruleId": d.rule, "level": level.get(d.severity, "note"),
                "message": {"text": d.message + (f" ({d.hint})" if d.hint else "")},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": path},
                    "region": {"startLine": max(d.line, 1)}}}],
            } for d in diags],
        }],
    }
    return json.dumps(doc, indent=2)

def mermaid(bf):
    """Boot-order graph: bootstrap -> kernel -> each script command in order."""
    from .checks import _cmd_lines
    lines = ["flowchart TD"]
    prev = None
    n = 0
    def node(label):
        nonlocal n, prev
        n += 1
        nid = f"n{n}"
        lines.append(f'    {nid}["{label}"]')
        if prev:
            lines.append(f"    {prev} --> {nid}")
        prev = nid
    if bf.boot:
        from .checks import boot_programs
        for prog in boot_programs(bf.boot)[0]:
            node(prog)
    for sc in bf.scripts:
        for _k, argv, bg, _m in _cmd_lines(sc.inline or []):
            if "=" in argv[0]:
                continue
            label = " ".join(argv[:3]).replace('"', "'") + (" &" if bg else "")
            node(label)
    return "\n".join(lines)
