#!/usr/bin/env python3
"""ROM banks after gg/tools/convert.py's: the cube icons (gg/gen/looks.bin) and the title's big buttons.

An icon's bank: 48 images of its cube (7.5 degrees a step), 4 tiles each (the player's places 1..3 in palette 1),
the 48 again mirrored for the mirrored view; its mini cube's 24, 2 tiles each (the second one empty), those
mirrored; 2 empty tiles.
The title's: the sky scrolls under the buttons, which stand still. So the 49 map cells they touch are drawn ahead
for each of the sky's 64 positions (TB_CELLS: play's 5 x 5, icon's and wrench's 4 x 3), 10 positions a bank; after
them the same on the plain sky (SHOW BG off), the sky's tiles and the buttons' pixels as masks (8 x 32 lines x 20)."""
import re, struct, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gg/tools"), str(ROOT / "tools")]
import gg_convert as GC
import gen_title_buttons as TB
GEN = ROOT / "gg/gen"
ICONS, NO_FLIP = 46, (15, 18, 19, 22)


def tile4(px):
    return bytes(sum((px[y * 8 + x] >> p & 1) << (7 - x) for x in range(8)) for y in range(8) for p in range(4))


def hflip(t):
    return tuple(t[y * 8 + 7 - x] for y in range(8) for x in range(8))


def turn1(t):
    return tuple(reversed(t))


def icons():
    src = {p.stem: p.read_text() for p in (ROOT / "src").rglob("*.c") if p.stem.startswith("cube_") or p.stem.startswith("mini_cube")}
    find = lambda n: next(GC.c_bytes(t, n + "[") for t in src.values() if re.search(r"const uint8_t %s\[[^;]*\{" % n, t))
    fr = [find("cube_icon_frames")[:24 * 64]]
    for k in range(5):
        d = find("cube_fd_frames_%d" % k)
        fr += [d[i:i + 1536] for i in range(0, len(d), 1536)]
    assert len(fr) >= ICONS
    mc = find("mini_cube_frames")
    of = MINI_OF
    out = b""
    for i in range(ICONS):
        im = []
        for s in range(24):
            im.append(GC.gb_tiles(fr[i][s * 64:s * 64 + 64]))
        im += im if i in NO_FLIP else [[turn1(t[3 - k]) for k in range(4)] for t in im]
        m = [GC.gb_tiles(mc[(of[i] * 12 + k) * 32:(of[i] * 12 + k) * 32 + 16])[0] for k in range(12)]
        m += [turn1(t) for t in m]
        b = b"".join(tile4(t) for x in im for t in x)
        b += b"".join(tile4(hflip(x[k])) for x in im for k in (2, 3, 0, 1))
        e = bytes(32)
        b += b"".join(tile4(t) + e for t in m) + b"".join(tile4(hflip(t)) + e for t in m) + e + e
        out += b.ljust(16384, b"\xff")
    return out


def title():
    sky = (ROOT / "src/graphics/bg_parallax_data_0.c").read_text().split("// Phase 0")[1].split("}")[0]
    sky = GC.gb_tiles(bytes(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2})", sky))[:768])
    place = {"1": 4, "2": 5, "3": 6, "c": 7, "y": 8}
    px = {}
    for n in TB.GRIDS:
        px.update({p: place[c] for p, c in TB.grid_px(n).items()})
    assert min(p[1] for p in px) >= 48 and max(p[1] for p in px) < 88
    boxes = [(TB.PLAY_X, 5, 6, 5), (TB.ICON_X, 4, 7, 3), (TB.WRENCH_X, 4, 7, 3)]     # x, columns, first row, rows

    def cells(p, plain):
        b = b""
        for x0, w, r0, h in boxes:
            c0 = (x0 - p) // 8
            for r in range(r0, r0 + h):
                for c in range(c0, c0 + w):
                    s = [0] * 64 if plain else sky[TB.sky_ty0(r) + c % 8]
                    b += tile4([px.get((c * 8 + x + p, r * 8 + y), s[y * 8 + x]) for y in range(8) for x in range(8)])
        return b
    every = {(c * 8 + x, r * 8 + y) for x0, w, r0, h in boxes for c in range(x0 // 8, x0 // 8 + w) for r in range(r0, r0 + h)
             for x in range(8) for y in range(8)}
    assert set(px) <= every
    d = b""
    for p in range(64):
        d += cells(p, 0)
        if p % 10 == 9:
            d = d.ljust((p // 10 + 1) * 16384, b"\xff")
    d += cells(0, 1)
    sky_at = len(d) % 16384
    s = (ROOT / "src/graphics/bg_parallax_data_0.c").read_text().split("// Phase 0")[1].split("}")[0]
    d += bytes(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2})", s))[:768]
    mask_at = len(d) % 16384
    for o in range(8):
        for y in range(52, 84):
            for c in range(20):
                d += bytes([sum(((c * 8 + o + k, y) in px) << (7 - k) for k in range(8))])
    # the rainbow (src/graphics/rainbow.c): the sky as a GBC colour, then the sky, its outline and body (BG
    # MODE's two brightnesses), the ground's 3 shades as Game Gear colours
    rb_at = len(d) % 16384
    s = (ROOT / "src/graphics/rainbow.c").read_text()
    rb = [int(x, 16) for x in re.findall(r"\{ (0x[0-9A-F]{4}), 0x", s)]
    assert len(rb) == 128

    def gg(c, f=16):
        q = [((c >> k & 31) * f >> 4) >> 1 for k in (0, 5, 10)]
        return q[0] | q[1] << 4 | q[2] << 8
    for c in rb:
        d += struct.pack("<9H", c, gg(c), gg(c, 8), gg(c, 11), gg(c, 11), gg(c, 13), gg(c, 12), gg(c, 6), gg(c, 3))
    assert len(d) <= 7 * 16384
    return d.ljust(7 * 16384, b"\xff"), sky_at, mask_at, rb_at


t = (ROOT / "src/graphics/mini_cube_icons.c").read_text()
MINI_OF = list(GC.c_bytes(t[:t.index("mini_cube_of_icon(uint8_t")], "mini_of_icon"))


def main():
    first = 16 + len((GEN / "data.bin").read_bytes()) // 16384
    a = icons()
    b, sky_at, mask_at, rb_at = title()
    (GEN / "looks.bin").write_bytes(b + a)
    n = len(a + b) // 16384
    assert first + n <= 256, "more than 4 MB"
    (GEN / "lv_looks.c").write_text("""/* Generated by gg/tools/looks.py - do not edit */
#include <stdint.h>
const uint8_t gg_title_bank = %d, gg_icon_bank = %d;
""" % (first, first + 7), newline="\n")
    (GEN / "looks.h").write_text("""/* Generated by gg/tools/looks.py - do not edit */
#define TITLE_SKY_AT 0x%04Xu    // in bank gg_title_bank + 6, from its start
#define TITLE_MASK_AT 0x%04Xu
#define TITLE_RAINBOW_AT 0x%04Xu
""" % (sky_at, mask_at, rb_at), newline="\n")
    print("looks: banks %d..%d" % (first, first + n - 1))


main()
