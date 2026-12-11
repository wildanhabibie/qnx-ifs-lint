"""Semantic checks for QNX 8.0 IFS buildfiles."""
from __future__ import annotations
import os, re, shlex
from .parser import Buildfile, Diag
from .elf import read_elf

VALID_CPUS = {"aarch64le", "x86_64"}
VALID_LAYOUTS = {"elf", "bin", "raw", "srec", "binary"}
INTERNAL_CMDS = {"display_msg", "procmgr_symlink", "reopen", "waitfor"}
SHELL_BUILTINS = {"export", "cd", "echo", "set", "unset", "exit", "["}
# Which device paths each well-known QNX resource manager creates
DEVICE_PROVIDERS = [
    (re.compile(r"^/dev/ser\d+$"), re.compile(r"^devc-ser")),
    (re.compile(r"^/dev/con\d*$"), re.compile(r"^devc-con")),
    (re.compile(r"^/dev/(hd|emmc|sd|mmcsd)\w*$"), re.compile(r"^devb-")),
    (re.compile(r"^/dev/pci$"), re.compile(r"^pci-server$")),
    (re.compile(r"^/dev/slog2?$"), re.compile(r"^slogger2$")),
    (re.compile(r"^/dev/(pipe)$"), re.compile(r"^pipe$")),
    (re.compile(r"^/dev/(random|urandom)$"), re.compile(r"^random$")),
    (re.compile(r"^/dev/mqueue$"), re.compile(r"^mqueue$")),
    (re.compile(r"^/dev/(socket|io-sock)\b.*$"), re.compile(r"^io-sock$")),
    (re.compile(r"^/dev/shmem$"), re.compile(r"^procnto")),
]

def _cmd_lines(body):
    """Yield (offset, argv, background, modifiers) for each script command."""
    for k, raw in enumerate(body):
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#"):
            continue
        mods = {}
        while line.startswith("["):
            end = line.find("]")
            if end < 0:
                break
            for tok in line[1:end].split():
                if "=" in tok:
                    a, b = tok.split("=", 1); mods[a] = b
                else:
                    mods[tok.lstrip("+-")] = not tok.startswith("-")
            line = line[end + 1:].strip()
        if not line:
            continue
        bg = line.endswith("&") and not line.endswith("&&")
        if bg:
            line = line[:-1].strip()
        try:
            argv = shlex.split(line)
        except ValueError:
            argv = line.split()
        if argv:
            yield k, argv, bg, mods

def boot_programs(boot):
    """Programs launched by the bootstrap, and env vars set before them.

    A bootstrap line may start with VAR=value tokens, e.g.
    PATH=/proc/boot LD_LIBRARY_PATH=/proc/boot procnto-smp-instr -v
    """
    progs, env = [], {}
    for raw in boot.inline or []:
        l = raw.split("#", 1)[0].strip()
        if not l:
            continue
        toks = l.split()
        while toks and re.match(r"^[A-Za-z_]\w*=", toks[0]):
            k, v = toks.pop(0).split("=", 1); env[k] = v
        if toks:
            progs.append(toks[0])
    return progs, env

def run_checks(bf: Buildfile, staging: list[str] | None = None) -> list[Diag]:
    D = list(bf.diags)
    add = lambda *a: D.append(Diag(*a))
    boot = bf.boot
    names = {}
    for e in bf.entries:
        if e.kind in ("boot",):
            continue
        key = e.target if e.target.startswith("/") else "/proc/boot/" + e.target
        if key in names:
            add("duplicate-target", "error", e.line,
                f"'{e.target}' is already placed in the image (line {names[key]})",
                "The later entry silently replaces the earlier one.")
        else:
            names[key] = e.line
        perms = e.attrs.get("perms")
        if isinstance(perms, str) and re.fullmatch(r"\d+", perms) and not re.fullmatch(r"[0-7]{3,4}", perms):
            add("bad-perms", "error", e.line, f"perms={perms} is not a valid octal mode")
    image_basenames = {e.basename for e in bf.entries if e.kind in ("file", "link", "inline")}

    # --- bootstrap ---
    cpu = None
    if not boot:
        add("no-boot", "warning", 1, "No bootstrap section ([virtual=cpu,layout] .boot = { ... })",
            "Without it the IFS is not bootable; fine only for secondary images.")
    else:
        v = boot.attrs.get("virtual")
        if isinstance(v, str):
            parts = v.split(",")
            cpu = parts[0]
            if cpu not in VALID_CPUS:
                add("bad-cpu", "error", boot.line, f"virtual={v}: CPU '{cpu}' is not a QNX 8.0 target",
                    "QNX 8.0 targets are aarch64le and x86_64 (64-bit only).")
            if len(parts) > 1 and parts[1] and parts[1] not in VALID_LAYOUTS:
                add("bad-layout", "warning", boot.line, f"virtual={v}: unknown layout '{parts[1]}'")
        if "physical" in boot.attrs:
            add("physical-model", "error", boot.line, "physical= addressing is not supported in QNX 8.0",
                "Use [virtual=<cpu>,<layout>].")
        progs, env = boot_programs(boot)
        if not progs or not progs[0].startswith("startup-"):
            add("no-startup", "error", boot.line, "Bootstrap must start with a startup-<board> program")
        kern = [p for p in progs if p.startswith("procnto")]
        if not kern:
            add("no-procnto", "error", boot.line, "Bootstrap does not launch the kernel (procnto-smp-instr)")
        elif kern[0] != "procnto-smp-instr":
            add("procnto-variant", "error", boot.line,
                f"'{kern[0]}' is not available in QNX 8.0",
                "QNX 8.0 ships only procnto-smp-instr; use the full name.")
        lp = env.get("LD_LIBRARY_PATH", "")
        if "/proc/boot" not in lp.split(":"):
            add("libpath-procboot", "warning", boot.line, "LD_LIBRARY_PATH does not include /proc/boot",
                "Libraries placed in the IFS live in /proc/boot.")
        if "/proc/boot" not in env.get("PATH", "").split(":"):
            add("path-procboot", "warning", boot.line, "PATH does not include /proc/boot")

    # --- startup script ---
    started: list[tuple[str, int]] = []
    if not bf.scripts:
        add("no-script", "warning", 1, "No [+script] section: nothing will be started after the kernel")
    for sc in bf.scripts:
        for k, argv, bg, mods in _cmd_lines(sc.inline or []):
            ln = sc.line + 1 + k
            cmd = argv[0]
            if re.match(r"^[A-Z_]+=", cmd):
                continue
            base = cmd.rsplit("/", 1)[-1]
            if cmd in INTERNAL_CMDS:
                if cmd in ("waitfor", "reopen") and len(argv) > 1:
                    dev = argv[1]
                    providers = [p for d, p in DEVICE_PROVIDERS if d.match(dev)]
                    if providers and not any(p.match(s) for p in providers for s, _ in started):
                        add("wait-before-start", "error", ln,
                            f"'{cmd} {dev}' but no driver that creates {dev} was started before it",
                            f"Start the matching resource manager earlier in the script (e.g. {providers[0].pattern.strip('^')}...).")
                    if len(argv) > 2 and not re.fullmatch(r"\d+(\.\d)?", argv[2]):
                        add("bad-wait-time", "error", ln, f"Wait time '{argv[2]}' must be seconds with at most one decimal")
                continue
            if cmd in SHELL_BUILTINS:
                continue
            started.append((base, ln))
            if not cmd.startswith("/") or cmd.startswith("/proc/boot/"):
                if base not in image_basenames:
                    add("missing-binary", "error", ln,
                        f"Script runs '{base}' but it is not included in the image",
                        f"Add '{base}' to the file list, or launch it from a filesystem mounted earlier with a full path.")
            cpu_mod = mods.get("cpu")
            if isinstance(cpu_mod, str) and not (cpu_mod == "*" or cpu_mod.isdigit()):
                add("bad-cpu-modifier", "error", ln, f"[cpu={cpu_mod}] must be a core number or *",
                    "For a full runmask use the 'on' utility.")
            if base in ("ksh", "sh", "slm") and not bg and k != len(sc.inline or []) - 1:
                add("blocking-foreground", "warning", ln,
                    f"'{base}' runs in the foreground before the end of the script",
                    "A foreground program that never exits blocks the rest of startup; add '&' or move it last.")

    # --- dynamic linking (needs --staging host directories) ---
    if staging:
        index = {}
        for root in staging:
            for dp, _dn, fns in os.walk(root):
                for fn in fns:
                    index.setdefault(fn, os.path.join(dp, fn))
        sonames = set(image_basenames)
        want_machine = {"aarch64le": "aarch64", "x86_64": "x86_64"}.get(cpu or "")
        any_dynamic = False
        for e in bf.entries:
            if e.kind != "file":
                continue
            hp = e.host or e.target
            hp = os.path.basename(hp) if not os.path.isabs(hp) else hp
            path = hp if os.path.isabs(hp) and os.path.exists(hp) else index.get(os.path.basename(hp))
            if not path:
                add("host-file-missing", "warning", e.line, f"'{hp}' not found in staging dirs")
                continue
            info = read_elf(path)
            if not info:
                continue
            if want_machine and info["machine"] != want_machine:
                add("arch-mismatch", "error", e.line,
                    f"'{e.basename}' is {info['machine']} but the image is {cpu}",
                    "Copy the binary from the matching target directory (e.g. $QNX_TARGET/aarch64le).")
            if info["dynamic"]:
                any_dynamic = True
            if info["soname"]:
                sonames.add(info["soname"])
            for lib in info["needed"]:
                if lib not in sonames and lib not in image_basenames:
                    add("missing-library", "error", e.line,
                        f"'{e.basename}' needs {lib}, which is not in the image",
                        f"Add '{lib}' to the buildfile (or a filesystem in LD_LIBRARY_PATH).")
        if any_dynamic and "ldqnx-64.so.2" not in image_basenames:
            add("no-runtime-linker", "error", 1, "Image has dynamic executables but no ldqnx-64.so.2",
                "Add ldqnx-64.so.2 (the QNX runtime linker) and libc.so.")
    order = {"error": 0, "warning": 1, "info": 2}
    D.sort(key=lambda d: (d.line, order.get(d.severity, 3)))
    return D
