"""Parser for QNX mkifs buildfiles (QNX SDP 8.0 syntax).

Produces a list of Entry objects (files, inline files, links, script commands)
with line numbers, plus syntax diagnostics found while parsing.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field

@dataclass
class Diag:
    rule: str
    severity: str  # error | warning | info
    line: int
    message: str
    hint: str = ""

@dataclass
class Entry:
    line: int
    target: str                 # path/name inside the image
    host: str | None = None     # host path (target=host form)
    attrs: dict = field(default_factory=dict)   # effective attributes
    inline: list[str] | None = None             # inline contents
    kind: str = "file"          # file | inline | link | boot | script

    @property
    def basename(self) -> str:
        return self.target.rstrip("/").rsplit("/", 1)[-1]

@dataclass
class Buildfile:
    path: str
    entries: list[Entry] = field(default_factory=list)
    diags: list[Diag] = field(default_factory=list)

    @property
    def boot(self):
        return next((e for e in self.entries if e.kind == "boot"), None)

    @property
    def scripts(self):
        return [e for e in self.entries if e.kind == "script"]

BOOL_RE = re.compile(r"^[+-][A-Za-z_][\w-]*$")
VAL_RE = re.compile(r"^[A-Za-z_][\w-]*=\S+$")

def strip_comment(line: str) -> str:
    out, q = [], False
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            out.append(line[i:i + 2]); i += 2; continue
        if c == '"':
            q = not q
        if c == "#" and not q:
            break
        out.append(c); i += 1
    return "".join(out).rstrip()

def parse_attr_block(text: str, line: int, diags: list) -> dict:
    attrs = {}
    if re.search(r"\s=|=\s", text):
        diags.append(Diag("attr-space", "error", line,
                          f"Space around '=' in attribute block [{text}]",
                          "mkifs requires attribute=value with no spaces around '='."))
        text = re.sub(r"\s*=\s*", "=", text)
    if re.search(r",\s", text):
        diags.append(Diag("attr-comma-space", "error", line,
                          f"Space after ',' in attribute block [{text}]",
                          "Spaces separate attributes, so 'virtual=cpu, layout' is read as two attributes. Remove the space."))
        text = re.sub(r",\s+", ",", text)
    for tok in text.split():
        if BOOL_RE.match(tok):
            attrs[tok[1:]] = tok[0] == "+"
        elif VAL_RE.match(tok):
            k, v = tok.split("=", 1)
            attrs[k] = v
        else:
            diags.append(Diag("attr-syntax", "error", line, f"Unrecognised attribute '{tok}'",
                              "Use [+name], [-name] or [name=value]."))
    return attrs

def take_brackets(s: str, line: int, diags: list):
    """Pull leading [..] blocks off s. Returns (attrs, rest, n_blocks)."""
    attrs, n = {}, 0
    s = s.lstrip()
    while s.startswith("["):
        end = s.find("]")
        if end < 0:
            diags.append(Diag("bracket", "error", line, "Unclosed '[' in attribute block"))
            return attrs, "", n
        attrs.update(parse_attr_block(s[1:end], line, diags))
        n += 1
        s = s[end + 1:].lstrip()
    return attrs, s, n

def split_name(rest: str):
    """Return (target, host, remainder) for 'target=host' or '"quoted"=...'."""
    rest = rest.strip()
    m = re.match(r'^"((?:[^"\\]|\\.)*)"\s*(=\s*(.*))?$', rest)
    if m:
        return m.group(1).replace('\\"', '"'), (m.group(3) or None), ""
    if "=" in rest:
        t, h = rest.split("=", 1)
        return t.strip(), h.strip() or None, ""
    return rest, None, ""

def parse(text: str, path: str = "<buildfile>") -> Buildfile:
    bf = Buildfile(path)
    diags = bf.diags
    sticky: dict = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]; ln = i + 1
        line = strip_comment(raw)
        i += 1
        if not line.strip():
            continue
        attrs, rest, nblocks = take_brackets(line, ln, diags)
        if nblocks > 1:
            diags.append(Diag("attr-multi-block", "warning", ln,
                              "Several [..] blocks on one line",
                              "QNX docs: put all attributes in a single set of brackets, separated by spaces."))
        if not rest:
            sticky.update(attrs)          # applies to all following files
            continue
        eff = {**sticky, **attrs}
        # inline file: name = {   (brace must end the line)
        m = re.match(r'^(".*?"|[^=\s]+)\s*=\s*\{\s*$', rest)
        if m:
            name = m.group(1).strip('"')
            body, depth, start = [], 1, ln
            while i < len(lines):
                l = lines[i]; i += 1
                unesc = re.sub(r"\\[{}\\]", "", l)
                if unesc.strip() == "}":
                    depth -= 1
                    if depth == 0:
                        break
                if "{" in unesc and unesc.strip().endswith("{"):
                    depth += 1
                body.append(l)
            else:
                diags.append(Diag("unclosed-inline", "error", start,
                                  f"Inline file '{name}' is never closed with '}}'",
                                  "The closing brace must be alone on its own line."))
            kind = "inline"
            if "virtual" in attrs or "physical" in attrs:
                kind = "boot"
            elif eff.get("script") is True:
                kind = "script"
            bf.entries.append(Entry(start, name, None, eff, body, kind))
            if kind == "script":
                sticky.pop("script", None)
            continue
        if "{" in rest or "}" in rest:
            diags.append(Diag("brace-position", "error", ln,
                              "Inline-file brace must end the line and the closing brace must stand alone",
                              "Write: name = {  ...contents...  }"))
            continue
        target, host, _ = split_name(rest)
        kind = "link" if eff.get("type") == "link" else "file"
        if eff.get("script") is True and kind == "file":
            kind = "script"
        bf.entries.append(Entry(ln, target, host, eff, None, kind))
    return bf
