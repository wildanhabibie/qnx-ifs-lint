# Devpost submission draft: qnx-ifs-lint

**Category:** Developer Tooling & Host Tools
**QNX version:** QNX SDP 8.0 · **Targets:** aarch64le, x86_64 · **Host:** Python 3.9+, any OS

## Inspiration
Most QNX boot problems are not bugs in code. They are one-character mistakes in the mkifs buildfile: a space after a comma in `[virtual=aarch64le, raw]`, a `waitfor /dev/ser1` placed before the serial driver starts, a binary the startup script runs but the image never includes. On the board they all look the same: a hang with no console. Porting from QNX 7 to 8.0 adds more (64-bit only, `procnto-smp-instr` only, no `physical=`).

## What it does
qnx-ifs-lint reads a buildfile, and optionally the host binaries it pulls in, and reports each problem with the line number and a fix hint before you run mkifs or touch hardware. It checks attribute and inline-file syntax, the QNX 8.0 bootstrap, the order of the startup script (devices waited on before their resource manager starts), missing or duplicate files, bad perms, and with `--staging` it reads the ELF files to find binaries built for the wrong CPU, `DT_NEEDED` libraries missing from the image and a missing `ldqnx-64.so.2`. Output is text, JSON, SARIF (for GitHub code scanning) or a Mermaid boot-order graph. Exit code gates CI.

## How we built it
Pure Python standard library, no dependencies. A parser that follows the mkifs rules for sticky attribute lines, `target=host` names and inline files; a rule engine that simulates the startup script in order; a small ELF64 reader for `e_machine`, `DT_NEEDED` and `DT_SONAME`; 14 unit tests, including real ELF files built on the host.

## Challenges
Getting the parser to follow mkifs exactly (attribute lines that apply to every later file, braces that must stand alone) and mapping device paths to the QNX resource managers that create them.

## What's next
More device-to-driver mappings from QNX 8.0 BSPs, checks for secondary filesystems (`mkqfs`), and a VS Code problem matcher.

## Build and run
See README.md. `python3 -m qnxifslint examples/broken.build`
