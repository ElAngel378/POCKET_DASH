#!/usr/bin/env python3
"""Builds ws/bin/POCKETDASH.wsc. Usage: python ws/tools/build.py [level ...]     (default: every level)

The compiler is Wonderful's (gcc for the WonderSwan's processor), in C:/msys64/opt/wonderful or $WONDERFUL. The levels' and songs'
data are converted again only when something they come from has changed."""
import hashlib
import os
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WS, GEN = ROOT / "ws", ROOT / "ws" / "gen"
BUILD = WS / "build"
WF = Path(os.environ.get("WONDERFUL", "C:/msys64/opt/wonderful"))
T = WF / "target" / "wswan" / "medium"
GCC = WF / "toolchain" / "gcc-ia16-elf" / "bin" / "ia16-elf-gcc.exe"
NM = GCC.with_name("ia16-elf-nm.exe")
SIZES = {2: 0, 4: 1, 8: 2, 16: 3, 32: 4, 64: 6, 128: 8, 256: 9}      # banks of 64 KB -> the header's size byte
ENV = dict(os.environ, TMP=str(BUILD), TEMP=str(BUILD), TMPDIR=str(BUILD), WONDERFUL_TOOLCHAIN=WF.as_posix(),
           PATH=os.pathsep.join([str(WF / "bin"), str(WF.parents[1] / "usr" / "bin"), os.environ["PATH"]]))


def run(*cmd, stop=True):
    r = subprocess.run([str(c) for c in cmd], cwd=ROOT, env=ENV, capture_output=True, text=True)
    if r.stdout or r.stderr:
        print((r.stdout + r.stderr).rstrip())
    if r.returncode and stop:
        sys.exit("failed: " + " ".join(str(c) for c in cmd))
    return r.returncode


def data(names):
    """the generated files, if what they come from has changed"""
    src = [f for d, p in ((ROOT / "levels" / "level_data", "*"), (ROOT / "music" / "Furnace", "*.fur"), (WS / "music", "*.xm"), (WS / "art", "*.png"), *[(WS / "tools", n + ".py") for n in ("shared", "convert", "looks", "shades", "music", "xm", "gbc_tiles")],
                          (ROOT / "src", "**/*.c"), (ROOT / "include", "*.h")) for f in d.glob(p) if f.is_file()]
    h = hashlib.sha256(" ".join(names).encode())
    for f in sorted(src):
        h.update(f.name.encode() + f.read_bytes())
    stamp = GEN / "stamp.txt"
    if stamp.exists() and stamp.read_text() == h.hexdigest():
        return
    GEN.mkdir(parents=True, exist_ok=True)
    for s, a in (("shared.py", []), ("convert.py", names)):
        run(sys.executable, WS / "tools" / s, *a)
    stamp.write_text(h.hexdigest())


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    data(sys.argv[1:])
    run(sys.executable, WS / "tools" / "menusrc.py")
    flags = ("-D__WONDERFUL__ -D__WONDERFUL_WSWAN__ -march=v30mz -mtune=v30mz -mregparmcall -ffreestanding -mcmodel=medium -msegelf "
             "-mcs-jump-tables -std=gnu11 -Wall -Wno-unknown-pragmas -Wno-comment -Wno-unused-function -O2 -fno-strict-aliasing").split()
    flags += ["-isystem", T / "include", "-I", WS / "compat", "-I", WS / "include", "-I", ROOT / "include"]
    srcs = sorted((WS / "src").glob("*.[cS]")) + [GEN / "levels.c", GEN / "player.c"]
    # the GBC's menu files: warnings of its own compiler's habits off. (ivopts: gcc turns a loop over a table in the ROM into
    # a moving near pointer, which reads the RAM)
    safe = ["-fno-ivopts"]
    menu = [*safe, "-include", WS / "menu" / "menu.h", "-I", WS / "menu", "-I", ROOT / "src", "-I", ROOT / "src" / "graphics", "-Wno-unused", "-Wno-pointer-sign", "-Wno-missing-braces"]
    own = {f: menu for f in sorted((GEN / "menu").glob("*.c"))}
    srcs += own
    own.update({WS / "src" / n: safe for n in ("gbc.c", "menus.c", "over.c", "finish.c")})
    objs = [BUILD / (f.stem + ".o") for f in srcs]
    with ThreadPoolExecutor(5) as ex:
        if any(list(ex.map(lambda so: run(GCC, *own.get(so[0], []), *flags, "-c", "-o", so[1], so[0], stop=False), zip(srcs, objs)))):
            sys.exit("not compiled")
    s1, elf, code = BUILD / "s1.elf", BUILD / "game.elf", BUILD / "code.wsc"
    run(GCC, "-r", "-o", s1, *objs, T / "lib" / "crt0.o", "-T%s" % (T / "link.ld").as_posix(), "-L", T / "lib", "-D__WONDERFUL__",
        "-L", WF / "toolchain/gcc-ia16-elf/lib/v30mz-segelf/medium", "-lws", "-lgcc")
    run(WF / "bin" / "wf-lua.exe", WF / "bin" / "wf-wswantool", "build", "rom", "-c", WS / "wfconfig.toml", "-o", code, "--output-elf", elf, s1)
    syms = subprocess.run([str(NM), str(elf)], capture_output=True, text=True).stdout
    (BUILD / "game.sym").write_text(syms)
    ram = [int(x.split()[0], 16) for x in syms.splitlines() if len(x.split()) == 3 and x.split()[1] in "bBdD"]
    print("RAM up to about %04X of 1BC0" % max(a for a in ram if a < 0x10000))
    c, d = code.read_bytes(), (GEN / "data.bin").read_bytes()
    n = next(k for k in SIZES if k * 65536 >= len(c) + len(d))
    rom = bytearray(d + b"\xff" * (n * 65536 - len(c) - len(d)) + c)
    rom[-6] = SIZES[n]
    rom[-2:] = struct.pack("<H", sum(rom[:-2]) & 0xFFFF)
    out = WS / "bin" / "POCKETDASH.wsc"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(rom)
    print("%s: %d KB, %d KB of it code" % (out.name, len(rom) >> 10, len(c) >> 10))


if __name__ == "__main__":
    main()
