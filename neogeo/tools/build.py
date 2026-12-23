#!/usr/bin/env python3
"""Builds neogeo/bin/pocketdash.zip (a cartridge for MAME) and neogeo.xml, MAME's list with it.
Usage: python neogeo/tools/build.py [level ...]     (default: every level)

The compiler is ngdevkit's (gcc for the 68000, SDCC's assembler for the Z80), in C:/msys64/opt/ngdevkit/ucrt64 or $NGDEVKIT. The levels'
and songs' data are converted again only when something they come from has changed."""
import hashlib
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NG = ROOT / "neogeo"
GEN, BUILD, BIN, SRC = NG / "gen", NG / "build", NG / "bin", NG / "src"
KIT = Path(os.environ.get("NGDEVKIT", "C:/msys64/opt/ngdevkit/ucrt64"))
M68, Z80 = KIT / "m68k-neogeo-elf", KIT / "z80-neogeo-ihx"
GCC = KIT / "bin" / "m68k-neogeo-elf-gcc.exe"
ENV = dict(os.environ, PATH=os.pathsep.join([str(KIT.parents[2] / "ucrt64" / "bin"), str(KIT / "bin"), os.environ["PATH"]]))
NAME, MB = "pocketdash", 1 << 20


def run(*cmd, stop=True):
    r = subprocess.run([str(c) for c in cmd], cwd=ROOT, env=ENV, capture_output=True, text=True)
    if r.stdout or r.stderr:
        print((r.stdout + r.stderr).rstrip())
    if r.returncode and stop:
        sys.exit("failed: " + " ".join(str(c) for c in cmd))
    return r.returncode


def data(names):
    """the generated files, if what they come from has changed"""
    src = [f for d, p in ((ROOT / "levels" / "level_data", "*"), (ROOT / "music" / "Furnace", "*.fur"), (ROOT / "ws" / "music", "*.xm"), (ROOT / "ws" / "art", "*.*"),
                          *[(ROOT / "ws" / "tools", n + ".py") for n in ("shared", "convert", "shades", "music", "xm", "gbc_tiles", "gbc_sprites")],
                          *[(NG / "tools", n + ".py") for n in ("convert", "music", "shared", "menusrc")],
                          *[(ROOT / "ws" / "tools", n + ".py") for n in ("menusrc", "looks", "gen_title_buttons")], *[(NG / "art", "*.bin")],
                          (ROOT / "src", "**/*.c"), (ROOT / "include", "*.h")) for f in d.glob(p) if f.is_file()]
    h = hashlib.sha256(" ".join(names).encode())
    for f in sorted(src):
        h.update(f.name.encode() + f.read_bytes())
    stamp = GEN / "stamp.txt"
    if stamp.exists() and stamp.read_text() == h.hexdigest():
        return
    for s, a in (("shared.py", []), ("convert.py", names), ("music.py", []), ("menusrc.py", [])):
        run(sys.executable, NG / "tools" / s, *a)
    stamp.write_text(h.hexdigest())


def main():
    for d in (GEN, BUILD, BIN):
        d.mkdir(parents=True, exist_ok=True)
    data(sys.argv[1:])
    # ------------ the 68000's program and the levels
    flags = ("-m68000 -mshort -O2 -fomit-frame-pointer -ffreestanding -fno-strict-aliasing -fno-tree-loop-distribute-patterns -std=gnu11 -Wall "
             "-Wno-unknown-pragmas -Wno-comment -Wno-unused-function -Wno-main").split()
    flags += ["-I", GEN, "-I", ROOT / "ws" / "compat", "-I", SRC, "-I", ROOT / "include"]
    srcs = sorted(SRC.glob("*.c")) + [GEN / "player.c", GEN / "data.s", GEN / "cols__bank.s", SRC / "header.s"]
    # the Game Boy's menu files: its own compiler's habits, no warnings of them
    menu = ["-include", ROOT / "ws" / "menu" / "menu.h", "-I", NG / "menu", "-I", ROOT / "ws" / "menu", "-I", ROOT / "src", "-I", ROOT / "src" / "graphics", "-Wno-unused", "-Wno-pointer-sign", "-Wno-missing-braces"]
    own = {f: menu for f in [*sorted((GEN / "menu").glob("*.c")), SRC / "gbc.c", SRC / "menus.c"]}
    srcs += sorted((GEN / "menu").glob("*.c")) + [GEN / "menuart.s"]
    objs = [BUILD / (f.stem + ".o") for f in srcs]
    with ThreadPoolExecutor(5) as ex:
        if any(list(ex.map(lambda so: run(GCC, *own.get(so[0], []), *flags, "-c", "-o", so[1], so[0], stop=False), zip(srcs, objs)))):
            sys.exit("not compiled")
    elf, lib = BUILD / "game.elf", M68 / "lib"
    run(GCC, "-m68000", "-nostdlib", "-o", elf, lib / "ngdevkit-crt0.o", lib / "ngdevkit-crti.o", *objs, "-T", lib / "ngdevkit.ld", "-L", lib, "-lngdevkit", "-lgcc", "-lc", "-lgcc", lib / "ngdevkit-crtn.o")
    (BUILD / "game.sym").write_text(subprocess.run([str(KIT / "bin" / "m68k-neogeo-elf-nm.exe"), str(elf)], capture_output=True, text=True, env=ENV).stdout)
    run(KIT / "bin" / "m68k-neogeo-elf-objcopy.exe", "-O", "binary", "-S", "-R", ".text2", elf, BUILD / "p.bin")
    p = bytearray((BUILD / "p.bin").read_bytes())
    used = len(p)
    assert used <= MB, "the program is over 1 MB: %d" % used
    p += b"\xff" * (MB - len(p))
    p[0::2], p[1::2] = p[1::2], p[0::2]
    run(KIT / "bin" / "m68k-neogeo-elf-objcopy.exe", "-O", "binary", "-S", "-j", ".text2", elf, BUILD / "p2.bin")
    p2 = bytearray((BUILD / "p2.bin").read_bytes())
    used2 = len(p2)
    assert used2 <= MB, "the columns are over 1 MB: %d" % used2
    p2 += b"\xff" * (MB - len(p2))
    p2[0::2], p2[1::2] = p2[1::2], p2[0::2]
    # ------------ the Z80's
    z = Z80 / "bin"
    run(z / "sdasz80.exe", "-g", "-l", "-p", "-u", "-I%s" % (Z80 / "include" / "nullsound").as_posix(), "-I%s" % GEN.as_posix(), "-o", BUILD / "sound.rel", SRC / "sound.s")
    run(z / "sdldz80.exe", "-b", "DATA=0xf800", "-m", "-w", "-i", BUILD / "sound.ihx", Z80 / "lib" / "nullsound.lib", BUILD / "sound.rel")
    run(z / "sdobjcopy.exe", "-I", "ihex", "-O", "binary", BUILD / "sound.ihx", BUILD / "m.bin", "--pad-to", 131072)
    # ------------ tiles, samples; nothing uses the text layer
    t = (GEN / "tiles.bin").read_bytes() + (GEN / "tiles_menu.bin").read_bytes()
    size = MB
    while size * 2 < len(t):
        size *= 2
    t += bytes(size * 2 - len(t))
    c1, c2 = bytearray(size), bytearray(size)
    c1[0::2], c1[1::2], c2[0::2], c2[1::2] = t[0::4], t[1::4], t[2::4], t[3::4]
    v = (GEN / "sound.bin").read_bytes()
    assert len(v) <= 16 * MB
    vs = [v[i:i + 4 * MB] for i in range(0, len(v), 4 * MB)]
    vs = [x + b"\x80" * (-len(x) % (MB if len(vs) == 1 else 4 * MB)) for x in vs]
    roms = {"p": [bytes(p), bytes(p2)], "c": [bytes(c1), bytes(c2)], "v": vs, "s": [bytes(131072)], "m": [(BUILD / "m.bin").read_bytes()]}
    files, args = [], []
    for k, parts in roms.items():
        args.append("-" + k)
        for i, d in enumerate(parts, 1):
            f = BUILD / ("%s-%s%d.%s%d" % (NAME, k, i, k, i))
            f.write_bytes(d)
            files.append(f)
            args.append(f)
    for a in (("-b", "cartridge", "-f", "zip", "-o", BIN / (NAME + ".zip")), ("-b", "hash", "-f", "mame", "-l", "Pocket Dash", "-o", BIN / "neogeo.xml")):
        run(sys.executable, KIT / "bin" / "romtool.py", *a[:4], *args, "-n", NAME, *a[4:])
    print("program and levels %d KB + %d KB, tiles %d KB, sound %.1f MB" % (used >> 10, used2 >> 10, len(t) >> 10, len(v) / MB))


if __name__ == "__main__":
    main()
