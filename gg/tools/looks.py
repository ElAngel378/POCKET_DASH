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


PAUSE_PAL = [(0, 0, 0), (255, 255, 255), (0, 0, 0), (176, 232, 96), (116, 196, 52), (255, 235, 20), (30, 245, 255), (180, 215, 255), (176, 244, 176), (92, 240, 56)]


CURSOR = ("00077000", "00711700", "07111170", "71111117", "71111117", "77777777")


def pause():
    """The pause menu's tiles (colours 1..9 of palette 1: PAUSE_PAL), in the order of gg/src/over.c"""
    G = ROOT / "src/graphics"
    src = "".join((G / f).read_text(encoding="utf8") for f in ("pause_buttons_cgb.inc", "practice_button_cgb.inc"))

    def button(name, w, top, bottom):       # -> 32 rows; the GBC's colour -> ours, for the two halves
        t = GC.gb_tiles(GC.c_bytes(src, name + "_tiles_cgb["))
        return [[(top if y < 16 else bottom)[t[(x // 8) * 4 + y // 8][(y % 8) * 8 + x % 8]] for x in range(w * 8)] for y in range(32)]
    play = button("pause_play", 4, (0, 1, 3, 5), (0, 1, 4, 5))
    menu = button("pause_menu", 3, (0, 1, 3, 6), (0, 1, 4, 6))
    rest = button("pause_restart", 3, (0, 1, 3, 6), (0, 1, 4, 6))
    prac = button("practice_button", 3, (0, 1, 3, 4), (0, 1, 3, 4))
    dia = button("practice_diamond", 1, (0, 8, 9, 1), (0, 8, 9, 1))
    for y in range(32):
        for x in range(8):
            prac[y][x + 8] = prac[y][x + 8] or dia[y][x]
    font = GC.c_bytes((G / "Font.c").read_text(), "FontPusab")
    text = [GC.gb_tiles(font[g * 16:g * 16 + 16])[0] for g in (13 + ord(c) - 65 for c in "PAUSED")]
    text = [[[(0, 2, 7, 1)[g[y * 8 + x]] for g in text for x in range(8)] if y < 8 else [0] * 48 for y in range(16)]][0]
    cursor = [[int(c) for c in r] for r in CURSOR] + [[0] * 8] * (16 - len(CURSOR))
    cell = lambda im, x, y: tile4([im[y + j][x + i] if 0 <= y + j < len(im) else 0 for j in range(8) for i in range(8)])
    pair = lambda im, x, y: cell(im, x, y) + cell(im, x, y + 8)
    b = b"".join(pair(text, x, 0) for x in range(0, 48, 8))
    for im in (menu, rest, prac):
        b += b"".join(pair(im, x, y) for x in (0, 8, 16) for y in (0, 16))
    b += b"".join(pair(play, x, y) for x in (0, 24) for y in (0, 16))
    b += pair(cursor, 0, 0)
    b += b"".join(pair(play, x, 30) for x in (8, 16))       # its last 2 lines, not selected
    for up in (0, -2):                                      # its middle, in map cells: selected, not selected (2 lower)
        b += b"".join(cell(play, x, y + up) for y in range(0, 32, 8) for x in (8, 16))
    assert len(b) == 78 * 32
    return b


LC_FONT = "ATEMPSCOINRYU0123456789/>"


def finish():
    """NEW BEST and LEVEL COMPLETE (gg/src/finish.c): colours 3 black, 4 white, 5..10 its own. -> tiles, defines"""
    G = ROOT / "src/graphics"
    rd = lambda n: (G / n).read_text(encoding="utf8")
    conv = lambda t, m: tile4([m[v] for v in t])
    at, b, D = {}, b"", []

    def add(name, tiles):
        nonlocal b
        D.append("#define %s %du" % (name, 78 + len(b) // 32))
        b += b"".join(tiles)
    text = (0, 3, 5, 6)
    nb = re.search(r"nb_gfx\[6\]\[64\] = \{(.*?)\n\};", rd("new_best_gfx.h"), re.S).group(1)
    add("A_NB", [conv(t, text) for t in GC.gb_tiles(bytes(int(x, 16) for x in re.findall(r"0x(\w\w)", nb)))])
    lc = rd("level_complete_gfx.c")
    for name, n in (("level_complete_text", "LEVEL"), ("practice_complete_text", "PRACT")):
        t = GC.gb_tiles(GC.c_bytes(lc, name + "_tiles["))
        add("A_LC_" + n, [conv(x, text) for x in t])
        D.append("#define N_LC_%s %du" % (n, len(t)))
        D.append("#define MAP_LC_%s %s" % (n, ", ".join(map(str, GC.c_bytes(lc, name + "_map[")))))
    board = GC.gb_tiles(GC.c_bytes(rd("settings_bg.c"), "settings_bg_tiles["))
    add("A_LC_BOX", [conv(board[k], (4, 7, 8, 3)) for k in (2, 3, 4, 5, 6, 7, 8, 9, 0x18, 0x19)])
    font = GC.gb_tiles(GC.c_bytes(rd("Font.c"), "FontPusab"))
    ex = GC.gb_tiles(GC.c_bytes((ROOT / "src/state_settings.c").read_text(encoding="utf8"), "extra_font_tiles["))
    glyph = lambda c: ex[1] if c == ">" else font[2 if c == "/" else 3 + int(c) if c.isdigit() else 13 + ord(c) - 65]
    add("A_LC_FONT", [conv((0,) * 64, (9,) * 4)] + [conv(glyph(c), (9, 3, 10, 4)) for c in LC_FONT])      # (first: the board)
    fx = GC.gb_tiles(GC.c_bytes(rd("end_fx_discs.c"), "end_fx_tiles["))
    m = (0, 4, 7, 8)
    disc = []
    for k in range(8):
        q = [fx[k * 4 + i] for i in range(4)]           # its quarter: 2 columns of 2 tiles
        fh, fv = lambda t: tuple(t[y * 8 + 7 - x] for y in range(8) for x in range(8)), lambda t: tuple(t[(7 - y) * 8 + x] for y in range(8) for x in range(8))
        up = [q[0], q[1], q[2], q[3], fh(q[2]), fh(q[3]), fh(q[0]), fh(q[1])]
        disc += up + [fv(up[i ^ 1]) for i in range(8)]
    add("A_DISC", [conv(t, m) for t in disc])
    add("A_STARS", [conv(t, m) for t in fx[32:36]])
    import sfx
    for k, v in sfx.make().items():
        D.append("#define A_SFX_%s 0x%04Xu" % (k, 0x8000 + 78 * 32 + len(b)))
        b += v
    import pcm
    D += pcm.make()[1]
    D.append('#define LC_FONT "%s"' % LC_FONT)
    return b, "\n".join(D) + "\n"


def main():
    import pcm
    first = 16 + len((GEN / "data.bin").read_bytes()) // 16384
    a = icons()
    fin, fin_h = finish()
    assert 78 * 32 + len(fin) <= 16384
    b, sky_at, mask_at, rb_at = title()
    (GEN / "looks.bin").write_bytes(b + a + (pause() + fin).ljust(16384, b"\xff") + pcm.make()[0])
    n = len(a + b) // 16384 + 2
    assert first + n <= 256, "more than 4 MB"
    (GEN / "lv_looks.c").write_text("""/* Generated by gg/tools/looks.py - do not edit */
#include <stdint.h>
const uint8_t gg_title_bank = %d, gg_icon_bank = %d, gg_over_bank = %d, gg_pcm_bank = %d;
""" % (first, first + 7, first + n - 2, first + n - 1), newline="\n")
    (GEN / "looks.h").write_text("""/* Generated by gg/tools/looks.py - do not edit */
#define TITLE_SKY_AT 0x%04Xu    // in bank gg_title_bank + 6, from its start
#define TITLE_MASK_AT 0x%04Xu
#define TITLE_RAINBOW_AT 0x%04Xu
#define PAUSE_COLOURS %s
""" % (sky_at, mask_at, rb_at, ", ".join("0x%03X" % (b >> 4 << 8 | g >> 4 << 4 | r >> 4) for r, g, b in PAUSE_PAL[1:])) + fin_h, newline="\n")
    print("looks: banks %d..%d" % (first, first + n - 1))


main()
