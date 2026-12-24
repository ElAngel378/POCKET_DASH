#!/usr/bin/env python3
"""Builds ngpc/bin/POCKETDASH.ngc. Usage: python ngpc/tools/build.py [level ...]     (default: every level)

gcc for the 8086 (Wonderful's: C:/msys64/opt/wonderful or $WONDERFUL), then tools/translate.py and link.py (README.md)."""
import hashlib
import os
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NG, GEN, BUILD = ROOT / "ngpc", ROOT / "ngpc" / "gen", ROOT / "ngpc" / "build"
WSGEN = ROOT / "ws" / "gen"
WF = Path(os.environ.get("WONDERFUL", "C:/msys64/opt/wonderful"))
GCC = WF / "toolchain" / "gcc-ia16-elf" / "bin" / "ia16-elf-gcc.exe"
ENV = dict(os.environ, TMP=str(BUILD), TEMP=str(BUILD), TMPDIR=str(BUILD), PATH=os.pathsep.join([str(WF / "bin"), str(WF.parents[1] / "usr" / "bin"), os.environ["PATH"]]))
FLAGS = ("-S -masm=intel -march=i80186 -mtune=i80186 -mregparmcall -ffreestanding -mcmodel=medium -msegelf -fno-jump-tables -std=gnu11 -Wall "
         "-Wno-unknown-pragmas -Wno-comment -Wno-unused-function -O2 -fno-strict-aliasing -fno-ivopts").split()
FLAGS += ["-I", NG / "compat", "-I", NG / "include", "-I", ROOT / "include", "-isystem", WF / "target" / "wswan" / "medium" / "include"]
MENU = ["-include", NG / "menu" / "menu.h", "-I", NG / "menu", "-I", ROOT / "ws" / "menu", "-I", ROOT / "src", "-I", ROOT / "src" / "graphics",
        "-Wno-unused", "-Wno-pointer-sign", "-Wno-missing-braces"]
DATA, SAVES = 0x240000, 0x3F0000


def run(*cmd, stop=True):
    r = subprocess.run([str(c) for c in cmd], cwd=ROOT, env=ENV, capture_output=True, text=True)
    if r.stdout or r.stderr:
        print((r.stdout + r.stderr).rstrip())
    if r.returncode and stop:
        sys.exit("failed: " + " ".join(str(c) for c in cmd))
    return r.returncode


def data(names):
    """the generated files, if what they come from has changed"""
    src = [f for d, p in ((ROOT / "levels" / "level_data", "*"), (ROOT / "ws" / "tools", "*.py"), (ROOT / "ws" / "art", "*.*"), (NG / "tools", "convert.py"), (NG / "tools", "art.py"), (NG / "tools", "music_ngpc.py"), (NG / "music", "*"),
                          (ROOT / "music" / "NeoGeoPocket", "*.fur"),
                          (ROOT / "src", "**/*.c"), (ROOT / "include", "*.h")) for f in d.glob(p) if f.is_file()]
    h = hashlib.sha256((" ".join(names) + ENV.get("DEEP_BASS", "1")).encode())
    for f in sorted(src):
        h.update(f.name.encode() + f.read_bytes())
    stamp = GEN / "stamp.txt"
    if stamp.exists() and stamp.read_text() == h.hexdigest():
        return
    GEN.mkdir(parents=True, exist_ok=True)
    WSGEN.mkdir(parents=True, exist_ok=True)
    run(sys.executable, ROOT / "ws" / "tools" / "shared.py")
    run(sys.executable, NG / "tools" / "convert.py", *names)
    stamp.write_text(h.hexdigest())


def asm(text):
    out = []
    for l in text.strip().splitlines():
        l = l.split(";")[0].strip()
        if not l:
            continue
        if l.endswith(":"):
            out.append(("label", l[:-1]))
        elif l.startswith("call <"):
            out.append(("call", l[6:-1]))
        elif l.startswith("br "):
            c, x = l[3:].split()
            out.append(("br", "" if c == "t" else c, x))
        else:
            out.append(("text", l))
    return out


START = """
di
ldf 0
ld xsp,0x6c00
ld xix,0x4002
ld xiy,0x4000
ldw (xiy),0
ld bc,0x13ff
ldirw (xix+),(xiy+)         ; the RAM up to the stack
ld xix,<__data+0>
ld xiy,<__image+0>
ld bc,<__words+0>
or bc,bc
br z none
ldirw (xix+),(xiy+)
none:
ld xwa,0
ld xbc,0
ld xde,0
ld xhl,0
ld xix,0
ld xiy,0
ld xiz,0
ld xbc1,0
ld xwa1,0
ld xde1,0
ld xhl1,0
ld xwa,<__isr+0>
ld (0x6fcc),xwa
ld xwa,<__line+0>
ld (0x6fd4),xwa
ld xwa,<__none+0>
ld (0x6fd8),xwa
ld (0x73),0x13             ; the line counter's interrupt, the recordings' pace (its requests go to the micro DMA)
ld xwa,0
ei 0
call <main>
over:
br t over
"""
ISR = """
push xix
push xiy
push xiz
push xwa1
push xbc1
push xde1
push xhl1
ex f,f'
push f
ldf 2
ld xde1,0
ld xhl,0
ld xix,0
ld xiy,0
ld xiz,0
ld xbc1,0
call <vblank_c>
pop f
ex f,f'
pop xhl1
pop xde1
pop xbc1
pop xwa1
pop xiz
pop xiy
pop xix
reti
"""


# the menus' next screen part (gbc.c Part), written while the line before it is drawn
LINE = """
push xwa
push xhl
ld xhl,0
ld hl,(<line_p+0>)
ld wa,(xhl+)
ld (0x8032),wa
ld wa,(xhl+)
ld (0x8034),wa
ld a,(xhl+)
ld (<line_p+0>),hl
or a,a
br z last
ld (0x22),a
pop xhl
pop xwa
reti
last:
res 0,(0x20)
pop xhl
pop xwa
reti
"""


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    data(sys.argv[1:])
    run(sys.executable, NG / "tools" / "menusrc.py")
    menu = sorted((GEN / "menu").glob("*.c"))
    srcs = sorted((NG / "src").glob("*.c")) + [GEN / "levels.c", WSGEN / "player.c"] + menu
    out = [BUILD / (f.stem + ".s") for f in srcs]
    with ThreadPoolExecutor(5) as ex:
        if any(list(ex.map(lambda so: run(GCC, *(MENU if so[0] in menu else ()), *FLAGS, "-o", so[1], so[0], stop=False), zip(srcs, out)))):
            sys.exit("not compiled")
    from link import RAM, ROM, Link
    from translate import Unit
    k = Link()
    k.units([Unit(f.stem, f.read_text()) for f in out])
    # variables with a first value: together, their image in the ROM
    lo = min([k.sym[n] for n, *_ in k.init], default=RAM)
    hi = max([k.sym[n] + len(d) for n, d, *_ in k.init], default=RAM)
    img = bytearray(hi - lo + (hi - lo) % 2)
    fix = []
    for n, d, rel, u in k.init:
        img[k.sym[n] - lo:k.sym[n] - lo + len(d)] = d
        fix += [(k.sym[n] - lo + o, kind, s, u) for o, kind, s in rel]
    k.place("__image", img)
    k.fix += [(k.sym["__image"] - ROM + o, kind, s, u) for o, kind, s, u in fix]
    k.sym["__data"], k.sym["__words"] = lo, len(img) // 2
    libs = {"__isr": ISR, "__line": LINE, "__none": "reti", "__start": START, "ng_restart": "di\ncall <__start>"}
    import lib
    libs.update(lib.ASM)
    k.functions([(n, asm(t)) for n, t in libs.items()])
    k.done()
    d = (GEN / "data.bin").read_bytes()
    assert len(k.rom) <= DATA - ROM, "%d bytes of program" % len(k.rom)
    rom = k.rom + b"\xff" * (DATA - ROM - len(k.rom)) + d[:SAVES - DATA] + b"\xff" * 0x10000 + d[SAVES - DATA:]
    rom += b"\xff" * (-len(rom) % (2 << 20) if len(rom) > 1 << 20 else (1 << 20) - len(rom))
    rom[:0x40] = b" LICENSED BY SNK CORPORATION" + struct.pack("<IHBB", k.sym["__start"], 0, 0, 0x10) + b"POCKET DASH " + bytes(16)
    (NG / "bin").mkdir(exist_ok=True)
    (NG / "bin" / "POCKETDASH.ngc").write_bytes(rom)
    (BUILD / "game.sym").write_text("".join("%06X %s\n" % (a, n) for n, a in sorted(k.sym.items(), key=lambda x: x[1])))
    (BUILD / "game.lst").write_text("".join("%06X %s\n" % l for l in k.lines))
    print("POCKETDASH.ngc: %.1f MB, program %d KB (%d KB code), RAM %d bytes of %d" % (len(rom) / 2**20, len(k.rom) >> 10, k.code_size >> 10, k.ram - RAM, 0x6C00 - RAM))


if __name__ == "__main__":
    main()
