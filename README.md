# qnx-ifs-lint

Static checks for **QNX SDP 8.0** `mkifs` buildfiles, so a broken boot image is caught on your desk instead of on the board.

A QNX image filesystem (IFS) is described by a buildfile. Small mistakes in it, such as a space inside an attribute block, `waitfor /dev/ser1` before the serial driver is started, a binary the script runs but the image never includes, or a 32-bit CPU left over from QNX 7, only show up as a silent hang at boot. `qnx-ifs-lint` reads the buildfile (and optionally the host binaries it pulls in) and reports those problems with line numbers and a fix hint.

- **Category:** Developer Tooling & Host Tools
- **QNX version:** QNX SDP 8.0
- **Targets checked:** `aarch64le` and `x86_64` images (for example Raspberry Pi 4 with the QNX 8.0 BSP, or the QNX 8.0 x86_64 VM)
- **Runs on:** any host with Python 3.9+ (Linux, macOS, Windows). No third-party packages.

## What it checks

| Rule | What it catches |
|---|---|
| `attr-space`, `attr-comma-space`, `attr-syntax`, `bracket`, `attr-multi-block` | Attribute block syntax mkifs rejects or misreads, e.g. `[virtual=aarch64le, raw]` |
| `brace-position`, `unclosed-inline` | Inline files whose braces are not on their own line |
| `bad-cpu`, `bad-layout`, `physical-model` | CPU and layout not valid for QNX 8.0 (64-bit only, no `physical=`) |
| `no-startup`, `no-procnto`, `procnto-variant` | Bootstrap without `startup-*`, or using `procnto` instead of `procnto-smp-instr` |
| `libpath-procboot`, `path-procboot` | `PATH` / `LD_LIBRARY_PATH` that do not include `/proc/boot` |
| `wait-before-start` | `waitfor` / `reopen` on a device whose resource manager has not been started yet (`/dev/ser*`, `/dev/slog`, `/dev/pci`, block devices, ...) |
| `bad-wait-time` | `waitfor` times with more than one decimal |
| `missing-binary` | Script runs a program that is not in the image |
| `bad-cpu-modifier` | `[cpu=0x3]` style runmasks (the script modifier takes one core number) |
| `blocking-foreground` | `ksh` or another long-running program in the foreground before the end of the script |
| `duplicate-target`, `bad-perms` | Two entries for the same path; non-octal `perms=` |
| `arch-mismatch`, `missing-library`, `no-runtime-linker`, `host-file-missing` | With `--staging`: binaries built for the wrong CPU, `DT_NEEDED` libraries not in the image, no `ldqnx-64.so.2` |

The ELF checks read the binaries directly (pure Python), so they work on any host without the QNX toolchain installed.

## Install and run

```sh
git clone <this repo>
cd qnx-ifs-lint
python3 -m qnxifslint examples/broken.build
```

With the QNX SDP 8.0 environment sourced (`source ~/qnx800/qnxsdp-env.sh`), point the ELF checks at the target directory:

```sh
python3 -m qnxifslint -s "$QNX_TARGET/aarch64le" -s ./build/aarch64le my-image.build
```

Other output formats:

```sh
python3 -m qnxifslint -f json  my-image.build     # machine readable
python3 -m qnxifslint -f sarif my-image.build     # GitHub code scanning / VS Code SARIF viewer
python3 -m qnxifslint -f mermaid my-image.build   # boot order graph
```

Exit code is `1` when there are errors (or any finding with `--werror`), so it can gate CI before `mkifs` runs.

## Use it in a QNX build

Run it right before `mkifs` in your Makefile:

```make
ifs.bin: my-image.build
	python3 -m qnxifslint -s $(QNX_TARGET)/aarch64le $<
	mkifs -v $< $@
```

## Example

```
$ python3 -m qnxifslint examples/broken.build
examples/broken.build:2: error: Space after ',' in attribute block [virtual=armle-v7, raw] [attr-comma-space]
examples/broken.build:2: error: virtual=armle-v7,raw: CPU 'armle-v7' is not a QNX 8.0 target [bad-cpu]
examples/broken.build:2: error: 'procnto' is not available in QNX 8.0 [procnto-variant]
examples/broken.build:9: error: 'waitfor /dev/ser1' but no driver that creates /dev/ser1 was started before it [wait-before-start]
examples/broken.build:12: error: Script runs 'io-sock' but it is not included in the image [missing-binary]
...
examples/broken.build: 9 error(s), 4 warning(s)
```

`examples/good.build` is a minimal QNX 8.0 Raspberry Pi 4 image that passes with no findings.

## Tests

```sh
python3 -m unittest discover -s tests -t .
```

The ELF tests build small shared objects with the host `gcc` to check `DT_NEEDED` and machine-type detection; they are skipped if `gcc` is missing.

## How it works

1. `qnxifslint/parser.py` turns the buildfile into entries (files, inline files, links, bootstrap, script) with effective attributes, following the mkifs rules for sticky attribute lines, `target=host` names and inline file braces.
2. `qnxifslint/checks.py` runs the QNX 8.0 rules over those entries and simulates the startup script in order, tracking which resource managers have been started before each `waitfor` / `reopen`.
3. `qnxifslint/elf.py` reads ELF64 program headers and the dynamic section to get `e_machine`, `DT_NEEDED` and `DT_SONAME`.
4. `qnxifslint/report.py` prints text, JSON, SARIF 2.1.0 or a Mermaid flowchart.

## License

Apache License 2.0. See `LICENSE`.
