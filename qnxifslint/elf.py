"""Minimal ELF reader: machine type and DT_NEEDED / DT_SONAME (stdlib only)."""
from __future__ import annotations
import struct

MACHINES = {62: "x86_64", 183: "aarch64"}

def read_elf(path: str):
    """Return dict(machine=..., needed=[...], soname=..., interp=...) or None if not ELF."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if data[:4] != b"\x7fELF" or data[4] != 2:   # 64-bit only (QNX 8.0 targets are 64-bit)
        return None
    end = "<" if data[5] == 1 else ">"
    e_machine = struct.unpack_from(end + "H", data, 18)[0]
    e_phoff, = struct.unpack_from(end + "Q", data, 32)
    e_phentsize, e_phnum = struct.unpack_from(end + "HH", data, 54)
    dyn = None; interp = None; loads = []
    for n in range(e_phnum):
        off = e_phoff + n * e_phentsize
        p_type, _flags, p_offset, p_vaddr, _pa, p_filesz = struct.unpack_from(end + "IIQQQQ", data, off)
        if p_type == 2:
            dyn = (p_offset, p_filesz)
        elif p_type == 3:
            interp = data[p_offset:p_offset + p_filesz].rstrip(b"\0").decode(errors="replace")
        elif p_type == 1:
            loads.append((p_vaddr, p_offset, p_filesz))
    needed, soname, strtab_addr, strsz = [], None, None, None
    tags = []
    if dyn:
        off, size = dyn
        for k in range(0, size, 16):
            tag, val = struct.unpack_from(end + "qQ", data, off + k)
            if tag == 0:
                break
            tags.append((tag, val))
            if tag == 5: strtab_addr = val
            if tag == 10: strsz = val
    def vaddr_to_off(addr):
        for va, of, sz in loads:
            if va <= addr < va + sz:
                return of + (addr - va)
        return addr
    if strtab_addr is not None:
        so = vaddr_to_off(strtab_addr)
        def s(i):
            j = data.index(b"\0", so + i)
            return data[so + i:j].decode(errors="replace")
        for tag, val in tags:
            if tag == 1: needed.append(s(val))
            if tag == 14: soname = s(val)
    return {"machine": MACHINES.get(e_machine, f"em{e_machine}"), "needed": needed,
            "soname": soname, "interp": interp, "dynamic": dyn is not None}
