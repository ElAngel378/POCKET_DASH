#!/usr/bin/env python3
"""Build a2600/bin/dryout.a26, the graphics test: the start of Dry Out.

    python a2600/tools/build_game.py

The level comes from the Game Boy game's own files (levels/), the song from a2600/music/DryOut.fur."""
import json
import math
import re
import xml.etree.ElementTree as ET

import gen_kernel
import tia_song
from build_musictest import A, CC65, REPO, run

B = A / "build"
COLS, LAST = 212, 197                                    # columns kept, where the test starts over
TOP = 57                                                 # map row of the screen's top row (63: on the ground)
CUBEX = 40
OBJECTS = 128                                            # at most (their number fits 7 bits)


def rows(name, vals, per=16):
    vals = list(vals)
    return f"{name}:" + "".join("\n        .byte " + ", ".join(f"${v & 255:02X}" for v in vals[i:i + per])
                               for i in range(0, len(vals), per)) + "\n"


# ---------------------------------------------------------------- the level
def collision():
    """[column][row 0-63]: src/level_collision.c kinds, as the Game Boy build made them"""
    data = REPO / "levels" / "level_data"
    raw = (data / "dryout.bin").read_bytes()
    novel = json.loads((data / "dryout_novel.json").read_text())
    names = {n: int(v, 16) for n, v in re.findall(r"#define (COL_\w+)\s+(0x[0-9A-Fa-f]+)",
                                                  (REPO / "include" / "collision.h").read_text())}
    table = None
    for f in ("famidash_metatiles_dmg.c", "famidash_metatiles.c"):
        text = (REPO / "include" / f).read_text()
        if table is None and "famidash_metatile_collision[" in text:
            a = text.index("{", text.index("famidash_metatile_collision["))
            body = re.sub(r"//[^\n]*|/\*.*?\*/", "", text[a + 1:text.index("};", a)], flags=re.S)
            table = [eval(v, {}, names) for v in (s.strip() for s in body.split(",")) if v]
    table += [0] * (256 - len(table))
    for m, d in novel.items():
        table[int(m)] = d["col"]
    return [[table[raw[x * 64 + r]] for r in range(64)] for x in range(COLS)]


# spikes as src/player.c has them (spike_shape): where in its cell each kind kills, x and y from - to
SPIKES = {8: ((4, 8), (4, 11)), 0x10: ((5, 7), (11, 15)), 0x17: ((0, 15), (11, 15)),
          0x34: ((2, 5), (8, 15)), 0x35: ((10, 12), (8, 15))}
OUTER, MIDDLE = ((3, 12), (3, 14)), ((6, 15), (8,))      # the cube's points: x, y


def spike_tables():
    """game.s spikes: per kind and y (x) of the cube in its row (column), which points can hit: 1, 2 the outer ones
    in the upper, lower row, 4, 8 the middle ones; x: the first column's kinds, then the second's"""
    ys, xs = [0] * 128, [0] * 256
    for k, ((x0, x1), (y0, y1)) in enumerate(SPIKES.values()):
        for p in range(16):
            for bit, (px, py) in ((1, OUTER), (4, MIDDLE)):
                for q in py:
                    if y0 <= (p + q & 15) <= y1:
                        ys[k * 16 + p] |= bit << (p + q >> 4)
                for q in px:
                    if x0 <= (p + q & 15) <= x1:
                        xs[(p + q >> 4) * 128 + k * 16 + p] |= bit * 3
    return rows("spikeY", ys) + ".align 256\n" + rows("spikeX", xs)


def level():
    cells = collision()
    at = lambda x, r: cells[x][r] if 0 <= x < COLS and r < 64 else 7
    is_solid = lambda v: v in (5, 7)
    solid, hazard, small, spikekind = [], [], [], []
    found = {}                                           # (row, column): kind
    for x in range(COLS):
        s = h = m = 0
        flat, low = set(), set()                         # solid kinds, small spike kinds: one per column
        for r in range(TOP, 64):
            v, b = at(x, r), 1 << 63 - r
            if is_solid(v):
                s |= b
                flat.add(v)
            elif v == 8:
                h |= b
                stands = r == 63 or is_solid(at(x, r + 1))
                found[63 - r, x] = ("up" if stands else "left" if is_solid(at(x + 1, r)) else
                                    "down" if is_solid(at(x, r - 1)) else "up")
            elif v == 0x10 or 0x20 <= v < 0x3A:
                m |= b
                low.add(v)
                found[63 - r, x] = "low"
            elif v == 0x17:
                m |= b
                low.add(v)
        solid.append(s | 0x80)
        assert len(flat) < 2 and len(low) < 2, (x, flat, low)
        hazard.append(h | 0x80 * (5 in flat))            # 80: its blocks have only their top half
        small.append(m)
        spikekind.append(16 * list(SPIKES).index(low.pop() if low else 8) | 0x80 * (at(x, 63) == 0x17))
    # the antennas and chains (TMX sprites)
    deco = {}
    root = ET.parse(REPO / "levels" / "chr_data" / "tmx" / "dryout.tmx").getroot()
    for o in root.iter("object"):
        kind = {"10044": "ball", "10045": "ball", "10046": "chain"}.get(o.get("gid"))
        x, r = int(float(o.get("x"))) // 16, int(float(o.get("y"))) // 16 - 1 + 37 - 63   # its row, from the ground up
        if kind and x < COLS and 0 <= -r < 7:
            deco[-r, x] = kind
    objs = []
    for r in range(7):
        x = 0
        while x < COLS:
            k = found.get((r, x))
            n = 1
            if k:
                while k != "left" and n < 3 and found.get((r, x + n)) == k:
                    n += 1
                objs.append((x, r, k, n))
            x += n
    busy = {(r, x) for x, r, k, n in objs}
    kept = 0
    for (r, x), k in sorted(deco.items(), key=lambda d: d[0][1]):
        near = any((r, x + d) in busy for d in range(-11, 12))
        if not near and not solid[x] >> r & 1:           # a decoration never makes a spike flicker
            objs.append((x, r, k, 1))
            busy.add((r, x))
            kept += 1
    objs.sort()
    turns = sum(1 for i, a in enumerate(objs) for b in objs[i + 1:] if a[1] == b[1] and b[0] - a[0] - a[3] < 9)
    print(f"{len(objs)} objects, {kept} of {len(deco)} decorations, {turns} pairs take turns")
    assert len(objs) < OBJECTS
    return solid, hazard, small, spikekind, objs


# ---------------------------------------------------------------- pictures
# an object: per double line (top first, 12; the first two stay empty: its colour comes after them) (left edge, right edge) from its middle:
# GRP1 is 8 clocks, the middle after the 6th; the missile goes on from there, 1, 2, 4 or 8 wide
WIDE = {0: 0, 3: 1, 4: 2, 6: 4, 10: 8}


def spike(widths, right=None):
    out = []
    for i, w in enumerate(widths):
        r = widths[i] if right is None else right[i]
        g = 0
        for k in range(8):
            d = k - 6                                    # 0: the first dot right of the middle
            if -w <= d < min(r, 2):
                g |= 0x80 >> k
        out.append((g, WIDE.get(r, 0)))
    return out


KINDS = {                                                # shape, colour
    "up": (spike([0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 6, 6]), 0x0E),
    "down": (spike([0, 0, 6, 6, 4, 4, 3, 3, 2, 2, 1, 1]), 0x0E),
    "low": (spike([0] * 8 + [2, 3, 6, 6]), 0x0E),
    "left": ([(0xFE & (1 << w + 1) - 2, 0) for w in (0, 0, 1, 2, 4, 5, 7, 7, 5, 4, 2, 1)], 0x0E),   # drawn twice as wide
    "ball": ([(g, 0) for g in (0, 0, 0x06, 0x0F, 0x0F, 0x06, 0, 0x06, 0, 0x06, 0, 0x06)], 0xCC),
    "chain": ([(g, 0) for g in (0, 0, 0x06, 0x09, 0x06, 0, 0x06, 0x09, 0x06, 0, 0x0F, 0x0F)], 0xCC),
}
COPIES = {1: 0, 2: 1, 3: 3}


def shapes():
    grp, nus, at = [0] * 12, [0] * 12, {}
    for k, (shape, _) in KINDS.items():
        at[k] = len(grp)
        for n in (1, 2, 3) if k in ("up", "down", "low") else (1,):
            for g, w in reversed(shape):                 # Y counts down
                # the missile shows when bit 4 of GRP1 is set (ENAM1 takes GRP1 / 8)
                assert not w or g & 0x10, (k, g, w)
                grp.append(g)
                nus.append(5 if k == "left" else ({0: 0, 1: 0, 2: 1, 4: 2, 8: 3}[w] << 4) | COPIES[n])
    for g, (shape, _) in KINDS.items():
        for v, w in shape:
            assert w or g == "left" or not v & 0x10, (g, hex(v))
    # the cube, 8 angles of a quarter turn, 12 empty lines around each
    art = ["########", "########", "##....##", "##.##.##", "##.##.##", "##....##", "########", "########"]
    cube, cube_at = [0] * 12, []
    for f in range(8):
        a = math.radians(f * 90 / 8)
        size = 1 + (math.cos(a) + math.sin(a) - 1) * .62
        lines = []
        for yy in range(12):
            b = 0
            for xx in range(8):
                hit = 0
                for i in range(6):
                    for j in range(6):
                        u, v = ((xx + (i + .5) / 6) / 4 - 1) * size, ((yy + (j + .5) / 6) / 6 - 1) * size
                        p, q = u * math.cos(a) + v * math.sin(a), v * math.cos(a) - u * math.sin(a)
                        if abs(p) < 1 and abs(q) < 1:
                            hit += art[int((q + 1) * 4)][int((p + 1) * 4)] == "#"
                b |= (hit >= 18) << 7 - xx
            lines.append(b)
        cube_at.append(len(cube) - 12)
        cube += lines[::-1] + [0] * 12
    assert len(grp) <= 256 and len(cube) <= 256
    pad = lambda v: v + [0] * (256 - len(v))
    (B / "shapes.inc").write_text(rows("s1", pad(grp)) + rows("s2", pad(nus)) + rows("s3", pad(cube)))
    return at, cube_at


def ground():
    """the ground tiles' edges, a tile = 16 playfield dots"""
    regs = {k: [] for k in gen_kernel.PF}
    for ph in range(16):
        dots = [(i + ph) % 16 == 15 for i in range(40)]
        for side, d in (("L", dots[:20]), ("R", dots[20:])):
            regs["P0" + side].append(sum(d[i] << 4 + i for i in range(4)))
            regs["P1" + side].append(sum(d[4 + i] << 7 - i for i in range(8)))
            regs["P2" + side].append(sum(d[12 + i] << i for i in range(8)))
    (B / "ground.inc").write_text("".join(rows("gr" + k, v) for k, v in regs.items()))


# ---------------------------------------------------------------- colours: (from column, sky, block hue, ground)
LIGHT, MID, DARK = [2, 4, 4, 6, 6, 8, 8], [2, 4, 4, 4, 6, 6, 8], [2, 2, 4, 4, 4, 6, 6]
STAGES = [(0, 0x40, LIGHT, 0x40, 0x46), (22, 0x40, MID, 0x40, 0x46), (46, 0x40, DARK, 0x40, 0x46),
          (68, 0x30, DARK, 0x30, 0x46), (100, 0x40, DARK, 0x40, 0x46), (112, 0x50, DARK, 0x50, 0x56),
          (124, 0x60, DARK, 0x60, 0x66), (138, 0x70, DARK, 0x70, 0x76), (152, 0x80, DARK, 0x80, 0x86),
          (170, 0x80, MID, 0x80, 0x86)]
BLOCK = [14, 0, 0, 0, 2, 0, 0, 0, 2, 0, 0, 0]             # from the top


def slot_tables(lab):
    lo, hi, hm = [], [], []
    for i in range(35):
        x = i * 4 + 2
        s = min(s for s in gen_kernel.SLOTS if 0 <= 3 * s - 63 - x <= 15)
        lo.append(lab[f"slot{s}"] & 255)
        hi.append(lab[f"slot{s}"] >> 8)
        hm.append((3 * s - 63 - x ^ 8) << 4)
    return rows("slotLo", lo) + rows("slotHi", hi) + rows("slotHm", hm)


def main():
    B.mkdir(exist_ok=True)
    solid, hazard, small, kind, objs = level()
    at, cube_at = shapes()
    ground()
    (B / "kernel.inc").write_text(gen_kernel.generate())
    src = (A / "src" / "musictest.s").read_text()
    a = src.index("music:  dec wait,x")
    (B / "player.inc").write_text(src[a:src.index("half:   .byte", a)].replace("music:  dec", "tick:   dec"))
    regs = tia_song.frames(A / "music" / "DryOut.fur")
    kinds = list(KINDS)
    lab = {f"slot{s}": 0 for s in gen_kernel.SLOTS} | {"stream": 0xF300}
    for _ in range(3):
        pairs, starts, phr, data = tia_song.pack(regs, lab["stream"]) if lab["stream"] != 0xF300 or _ == 0 else song
        song = pairs, starts, phr, data
        pad = pairs + [(0, 0)] * (tia_song.PAIRS - len(pairs))
        (B / "song.inc").write_text(
            f"starts: .word {starts[0]}, {starts[1]}\n" + rows("audc", (c for c, _ in pad)) +
            rows("audf", (f for _, f in pad)) + rows("phlo", (p & 255 for p in phr)) +
            rows("phhi", (p >> 8 for p in phr)) + rows("stream", data))
        text = rows("solid", solid) + ".align 256\n" + rows("hazard", hazard) + ".align 256\n" + rows("small", small)
        text += ".align 256\n" + rows("kinds", kind)
        text += rows("obcol", [o[0] for o in objs] + [255]) + rows("obrow", [o[1] for o in objs])
        text += rows("obkind", [kinds.index(o[2]) for o in objs]) + rows("obnum", [o[3] for o in objs])
        text += rows("kindAt", [at[k] for k in kinds]) + rows("kindCol", [KINDS[k][1] for k in kinds])
        text += rows("times12", (0, 12, 24)) + rows("bits", [64 >> i for i in range(7)] + [128] + [0] * 8 + [64])
        text += rows("cubeAt", cube_at) + rows("stageCol", [s[0] for s in STAGES] + [255])
        text += rows("skies", [v for _, hue, lum, _, _ in STAGES for v in [hue | l for l in lum[::-1]] + [0]])
        text += rows("stageHue", [s[3] for s in STAGES]) + rows("grounds", [s[4] for s in STAGES])
        text += ".align 256\n" + spike_tables()
        text += rows("blockShade", BLOCK[::-1]) + slot_tables(lab)
        text += f"NOTHING = 0\nCUBENONE = 228\nLASTCOL = {LAST}\nCUBECOL = $CA\nCUBEHM = $E0\nSPEED = 711\n"
        (B / "level.inc").write_text(text)
        run(CC65 / "ca65.exe", "-g", "-I", B, "-o", "g.o", A / "src" / "game.s")
        run(CC65 / "ld65.exe", "-C", A / "src" / "game.cfg", "-Ln", "g.lbl", "-m", "g.map", "-o", "g.bin", "g.o")
        lab = {l.split()[2][1:]: int(l.split()[1], 16) for l in (B / "g.lbl").read_text().splitlines()}
    rom = (B / "g.bin").read_bytes()
    assert len(rom) == 16384, len(rom)
    out = A / "bin" / "dryout.a26"
    out.write_bytes(rom)
    for seg, size in re.findall(r"^(KERNEL|LOGIC|MUSIC|ZEROPAGE)\s+\w+\s+\w+\s+(\w+)", (B / "g.map").read_text(), re.M):
        print(f"{seg}: {int(size, 16)} bytes")
    print(out)
    return rom, lab


if __name__ == "__main__":
    main()
