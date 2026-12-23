#!/usr/bin/env python3
"""Builds the sound test ws/bin/MIXTEST.wsc. Usage: python ws/mixer/mixtest.py [song ...]      (names of ws/music/*.xm)"""
import struct
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build as B
import xm

HERE = Path(__file__).resolve().parent
OUT = B.BUILD / "mixer"
NAMES = dict(STEREOMA="STEREO MADNESS", BACKOT="BACK ON TRACK", POLAR="POLARGEIST", DRY="DRY OUT", BASEAB="BASE AFTER BASE", CANTLG="CANT LET GO",
             JUMPER="JUMPER", TIME="TIME MACHINE", CYCLES="CYCLES", XSTEP="XSTEP", CLTRFNK="CLUTTERFUNK", TOE="THEORY OF EVERYTHING",
             ELECTRO="ELECTROMAN ADVENTURES", CLUBSTEP="CLUBSTEP", DYNAMIX="ELECTRODYNAMIX", HEXAGON="HEXAGON FORCE", BLASTP="BLAST PROCESSING",
             MENU="MENU LOOP", PRACTICE="STAY INSIDE ME", ULTIMATE="ULTIMATE DESTRUCTION")


def level(x):
    return max(1e-6, float(abs(x).max()))


def one(name):
    """what a song's bytes are made of: channels in the mixer's order, volumes for the three ways, ticks"""
    s = xm.Song(B.WS / "music" / (name + ".xm"))
    v = s.voices()
    order = sorted(range(8), key=lambda c: -level(v[c]))      # loud ones together: a waveform's 4 bits are used best
    v = v[order]
    top = 32000
    m0 = min(127, int(top / level(v.sum(0))))
    m1, hw = [], []
    for k in range(4):
        most = min(127, top / level(v[2 * k:2 * k + 2].sum(0)))
        h = min(15, max(1, int(np.ceil(16 * m0 / most))))      # as loud as the first way: 16 m0 = m1 * hw
        hw.append(h)
        m1.append(min(127, int(round(16 * m0 / h))) if h < 15 else int(min(most, 16 * m0 / h)))
    m2 = min(127, int(top / max(level(v[0::2].sum(0)), level(v[1::2].sum(0)))))
    body, last = [], [dict(st=None, vol=None) for _ in range(8)]
    for i, (n, row) in enumerate(s.ticks):
        ev = b""
        k = 0
        for j, c in enumerate(order):
            a, step, vol = row[c]
            f, d, vol = 0, b"", int(round(vol * 255 / 64))
            if a:
                f |= 8
                d += struct.pack("<BH", *a)
            if last[j]["st"] != step or i == s.loop:
                f |= 16
                d += struct.pack("<HB", step & 0xFFFF, step >> 16)
            if last[j]["vol"] != vol or i == s.loop:
                f |= 32
                d += bytes([vol])
            last[j] = dict(st=step, vol=vol)
            if f:
                ev += bytes([j | f]) + d
                k += 1
        assert 2 <= n < 256
        body.append(bytes([n, k]) + ev)
    return name, s.smp, body, s.loop, ([m0] * 4, m1, [m2] * 4), hw, order, len(s.ticks)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    names = sys.argv[1:] or list(NAMES)
    with ProcessPoolExecutor(5) as ex:
        done = list(ex.map(one, names))
    banks, smp, sng, first = [bytearray()], [], [], 0

    def put(d):
        for i, b in enumerate(banks):
            if len(b) + len(d) <= 65535:
                break
        else:
            i, b = len(banks), bytearray()
            banks.append(b)
        b += d
        return i, len(b) - len(d)
    for name, ss, body, loop, mult, hw, order, _ in done:
        for y, end, ll in ss:
            i, at = put(y.tobytes())
            smp.append("{%d, %d, %d, %d}" % (at, at + end, ll, i))
        i, b, lo = len(banks), bytearray(), 0           # the ticks: banks of their own, one after the other
        banks.append(b)
        for k, t in enumerate(body):
            if len(b) + len(t) > 65500:
                b.append(1)
                b = bytearray()
                banks.append(b)
            if k == loop:
                assert len(banks) == i + 1
                lo = len(b)
            b += t
        b.append(0)
        q = lambda a: "{%s}" % ", ".join(map(str, a))
        sng.append('{"%s", %d, 0, %d, %d, {%s}, %s}' % (NAMES.get(name, name), i, lo, first, ", ".join(map(q, mult)), q(hw)))
        first += len(ss)
        print("%-9s samples %3d KB, notes %2d KB, volumes %s, channels %s" % (name, sum(len(x[0]) for x in ss) >> 10, sum(map(len, body)) >> 10, (mult[0][0], mult[1], mult[2][0], hw), order))
    import re
    font = re.search(r"FontPusab\[\] =\s*\{(.*?)\};", (B.ROOT / "src/graphics/Font.c").read_text(), re.S)[1]
    (OUT / "songs.h").write_text('''#pragma once
#include <stdint.h>
typedef struct { uint16_t start, end, loop; uint8_t bank; } Sample;
typedef struct { const char *name; uint8_t bank; uint16_t at, loop, first; uint8_t mult[3][4], hw[4]; } Song;
#define SONGS %d
static const Sample samples[] = {%s};
static const Song songs[] = {%s};
static const uint8_t font[] = {%s};
''' % (len(sng), ", ".join(smp), ",\n    ".join(sng), font))
    data = b"".join(bytes(b).ljust(65536, b"\xff") for b in banks)
    flags = ("-D__WONDERFUL__ -D__WONDERFUL_WSWAN__ -march=v30mz -mtune=v30mz -mregparmcall -ffreestanding -mcmodel=medium -msegelf "
             "-mcs-jump-tables -std=gnu11 -Wall -O2 -fno-strict-aliasing").split() + ["-isystem", B.T / "include", "-I", OUT]
    objs = []
    for f in (HERE / "main.c", HERE / "mix.S"):
        objs.append(OUT / (f.stem + ".o"))
        B.run(B.GCC, *flags, "-c", "-o", objs[-1], f)
    s1, elf, code = OUT / "s1.elf", OUT / "mixtest.elf", OUT / "code.wsc"
    B.run(B.GCC, "-r", "-o", s1, *objs, B.T / "lib" / "crt0.o", "-T%s" % (B.T / "link.ld").as_posix(), "-L", B.T / "lib", "-D__WONDERFUL__",
          "-L", B.WF / "toolchain/gcc-ia16-elf/lib/v30mz-segelf/medium", "-lws", "-lgcc")
    B.run(B.WF / "bin" / "wf-lua.exe", B.WF / "bin" / "wf-wswantool", "build", "rom", "-c", B.WS / "wfconfig.toml", "-o", code, "--output-elf", elf, s1)
    (OUT / "mixtest.sym").write_text(subprocess.run([str(B.NM), str(elf)], capture_output=True, text=True).stdout)
    c = code.read_bytes()
    n = next(k for k in B.SIZES if k * 65536 >= len(c) + len(data))
    rom = bytearray(data + b"\xff" * (n * 65536 - len(c) - len(data)) + c)
    rom[-6] = B.SIZES[n]
    rom[-2:] = struct.pack("<H", sum(rom[:-2]) & 0xFFFF)
    (B.WS / "bin" / "MIXTEST.wsc").write_bytes(rom)
    print("MIXTEST.wsc: %d KB, %d songs, %d KB of data" % (len(rom) >> 10, len(sng), len(data) >> 10))


if __name__ == "__main__":
    main()
