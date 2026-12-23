#!/usr/bin/env python3
"""What the menus and the screens over a level show and play that is no Game Boy tile of the menus' own files (convert.py puts it into the
ROM's data): every cube icon's pictures, the title's sky and big buttons, the pause menu, NEW BEST, LEVEL COMPLETE, the three recordings.

An icon: 48 pictures of its cube (7.5 degrees a step), 24 of its mini cube, 4 tiles each. The art over a level is in colours 1.. of a
palette of its own, listed here; ws/gen/looks.h has the places."""
import re
from pathlib import Path

import numpy as np

import gbc_tiles as GT
import gen_title_buttons as TB
import shades

ROOT = Path(__file__).resolve().parents[2]
G = ROOT / "src" / "graphics"
ICONS, NO_FLIP = 46, (15, 18, 19, 22)
SOUNDS = (("play_sound_data", "sfx_data.c"), ("quit_sound_data", "sfx_data.c"), ("level_complete_sfx_data", "level_complete_sfx.c"))
hexes = lambda s: bytes(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2})", s))
read = lambda n: (G / n).read_text(encoding="utf8")
tile = GT.gg_tile_bytes
turn = lambda t: tuple(reversed(t))
recolour = lambda t, m: tile([m[v] for v in t])


def rgb(*c):
    return ", ".join("0x%03X" % (r >> 4 << 8 | g >> 4 << 4 | b >> 4) for r, g, b in c)


def icons():
    src = {p.stem: p.read_text() for p in (ROOT / "src").rglob("*.c") if p.stem.startswith(("cube_", "mini_cube"))}
    find = lambda n: bytes(next(GT.c_bytes(t, n + "[") for t in src.values() if re.search(r"const uint8_t %s\[[^;]*\{" % n, t)))
    fr = [find("cube_icon_frames")[:24 * 64]]
    for k in range(5):
        d = find("cube_fd_frames_%d" % k)
        fr += [d[i:i + 1536] for i in range(0, len(d), 1536)]
    t = src["mini_cube_icons"]
    of, mc, out, none = list(GT.c_bytes(t[:t.index("mini_cube_of_icon(uint8_t")], "mini_of_icon")), find("mini_cube_frames"), [], bytes(96)
    for i in range(ICONS):
        im = [GT.gb_tiles(fr[i][s * 64:s * 64 + 64]) for s in range(24)]
        im += im if i in NO_FLIP else [[turn(t[3 - k]) for k in range(4)] for t in im]
        m = [GT.gb_tiles(mc[(of[i] * 12 + k) * 32:(of[i] * 12 + k) * 32 + 16])[0] for k in range(12)]
        out.append(b"".join(tile(t) for x in im for t in x) + b"".join(tile(t) + none for t in m + [turn(t) for t in m]))
    return out


T_SKY, T_SKY_N = 414, 87       # ws/src/gbc.c


def title():
    """-> the buttons' tiles (colours 4..8 of the first sprite palette), then GDA's background: its tiles (in the GBC's colours
    for the sky: 4 sky, 5 border, 6 body), its map; and the 3 rows of its ground, 8 tiles each (colours 8..15). [(x, y, tile)] of the buttons"""
    sq, maps = shades.squares()
    assert len(sq) == T_SKY_N and T_SKY + T_SKY_N <= 512
    sky = b"".join(tile([(4, 4, 6, 5)[v] for v in t]) for t in sq)
    sky += b"".join((m + T_SKY | 3 << 9).to_bytes(2, "little") for m in maps[0])
    cells = shades.ground_cells()
    sky += b"".join(tile([v + 7 for v in cells[k >> 1][c >> 1][(k & 1) * 2 + (c & 1)]]) for k in range(3) for c in range(8))
    px, d, at = {}, b"", []
    for n in TB.GRIDS:
        px.update({p: 4 + "123cy".index(c) for p, c in TB.grid_px(n).items()})
    xs, ys = [p[0] for p in px], [p[1] for p in px]
    for y in range(min(ys), max(ys) + 1, 8):
        x = min(xs)
        while x <= max(xs):
            if not any((x, y + j) in px for j in range(8)):
                x += 1
                continue
            t = [px.get((x + i, y + j), 0) for j in range(8) for i in range(8)]
            at.append((x, y, len(d) // 32))
            d += tile(t)
            x += 8
    return d + sky, at


CURSOR = ("00077000", "00711700", "07111170", "71111117", "71111117", "77777777")
PAUSE_PAL = [(255, 255, 255), (0, 0, 0), (176, 232, 96), (116, 196, 52), (255, 235, 20), (30, 245, 255), (180, 215, 255), (176, 244, 176), (92, 240, 56)]


class Art:
    def __init__(self):
        self.d, self.h = b"", []

    def add(self, name, tiles):
        self.h.append("#define A_%s %du" % (name, len(self.d) // 32))
        self.h.append("#define N_%s %du" % (name, len(tiles)))
        self.d += b"".join(tiles)


def pause(a):
    src = read("pause_buttons_cgb.inc") + read("practice_button_cgb.inc")

    def button(name, w, top, bottom):       # 32 rows; the GBC's colour -> ours, for the two halves
        t = GT.gb_tiles(bytes(GT.c_bytes(src, name + "_tiles_cgb[")))
        return [[(top if y < 16 else bottom)[t[(x // 8) * 4 + y // 8][(y % 8) * 8 + x % 8]] for x in range(w * 8)] for y in range(32)]
    prac, dia = button("practice_button", 3, (0, 1, 3, 4), (0, 1, 3, 4)), button("practice_diamond", 1, (0, 8, 9, 1), (0, 8, 9, 1))
    for y in range(32):
        for x in range(8):
            prac[y][x + 8] = prac[y][x + 8] or dia[y][x]
    font = bytes(GT.c_bytes(read("Font.c"), "FontPusab"))
    a.add("PAUSED", [recolour(GT.gb_tiles(font[g * 16:g * 16 + 16])[0], (0, 2, 7, 1)) for g in (13 + ord(c) - 65 for c in "PAUSED")])
    a.add("CURSOR", [tile([int(c) for r in CURSOR for c in r] + [0] * 16)])
    for name, im in (("MENU", button("pause_menu", 3, (0, 1, 3, 6), (0, 1, 4, 6))), ("PLAY", button("pause_play", 4, (0, 1, 3, 5), (0, 1, 4, 5))),
                     ("RESTART", button("pause_restart", 3, (0, 1, 3, 6), (0, 1, 4, 6))), ("PRACTICE", prac)):
        a.add(name, [tile([im[y + j][x + i] for j in range(8) for i in range(8)]) for x in range(0, len(im[0]), 8) for y in range(0, 32, 8)])


LC_FONT = " ATEMPSCOINRYU0123456789/>"
# colours 1..3: outline, light and shaded fill of a text; 4..6: the discs and stars
OVER_PAL = [(0, 0, 0), (255, 240, 120), (230, 150, 30)], [(20, 48, 6), (176, 226, 64), (104, 178, 28)], [(10, 40, 72), (120, 236, 244), (44, 170, 220)]
FX_PAL = [(255, 255, 255), (255, 240, 140), (170, 236, 255)]


def over(a):
    text, tiles = (0, 1, 2, 3), lambda t, n: GT.gb_tiles(bytes(GT.c_bytes(t, n)))
    nb = re.search(r"nb_gfx\[6\]\[64\] = \{(.*?)\n\};", read("new_best_gfx.h"), re.S)[1]
    a.add("NB", [recolour(t, text) for t in GT.gb_tiles(hexes(nb))])
    a.h.append("#define NB_WIDTH " + re.search(r"nb_width\[6\] = \{([^}]*)\}", read("new_best_gfx.h"))[1])
    lc = read("level_complete_gfx.c")
    for name, n in (("level_complete_text", "LEVEL"), ("practice_complete_text", "PRACT")):
        a.add("LC_" + n, [recolour(t, text) for t in tiles(lc, name + "_tiles[")])
        a.h.append("#define MAP_LC_%s %s" % (n, ", ".join(map(str, GT.c_bytes(lc, name + "_map[")))))
    fx = tiles(read("end_fx_discs.c"), "end_fx_tiles[")
    a.add("FX", [recolour(t, (0, 4, 5, 6)) for t in fx])
    # the box: map cells, the settings' board. Colours 1..4 its frame's, 5..8 the board's with its letters
    s = read("settings_bg.c")
    board = tiles(s, "settings_bg_tiles[")
    a.add("BOX", [recolour(board[k], (1, 2, 3, 4)) for k in (2, 3, 4, 5, 6, 7, 8, 9, 0x18, 0x19)])
    p = re.findall(r"RGB(8?)\(\s*(\d+),\s*(\d+),\s*(\d+)\s*\)|0x([0-9A-Fa-f]{4})", re.sub(r"//[^\n]*", "", s[s.index("settings_bg_palettes["):]).split("};")[0])
    col = [tuple((int(h, 16) >> k & 31) * 255 // 31 for k in (0, 5, 10)) if h else tuple(int(v) if e else int(v) * 255 // 31 for v in (x, y, z)) for e, x, y, z, h in p]
    font = tiles(read("Font.c"), "FontPusab")
    ex = tiles((ROOT / "src" / "state_settings.c").read_text(encoding="utf8"), "extra_font_tiles[")
    glyph = lambda c: (0,) * 64 if c == " " else ex[1] if c == ">" else font[2 if c == "/" else 3 + int(c) if c.isdigit() else 13 + ord(c) - 65]
    a.add("FONT", [recolour(glyph(c), (5, 6, 7, 8)) for c in LC_FONT])
    a.h += ['#define LC_FONT "%s"' % LC_FONT, "#define BOX_COLOURS " + rgb(*col[4:12]), "#define FX_COLOURS " + rgb(*FX_PAL), "#define PAUSE_COLOURS " + rgb(*PAUSE_PAL)]
    a.h += ["#define %s_COLOURS %s" % (n, rgb(*c)) for n, c in zip(("NB", "LC", "LC_PRACT"), OVER_PAL)]


def recording(name, file):
    """the GBC's 4 bit recording, 8192 a second -> 8 bits signed, 12000"""
    t = (ROOT / "src" / "sfx" / file).read_text(encoding="utf8")
    b = GT.c_bytes(t, name + "[")
    x = np.array([n for v in b for n in (v >> 4, v & 15)], float)
    x -= x.mean()
    n0 = len(x) + 2048
    n0 += -n0 % 512                             # (512 samples are 750)
    n = n0 * 12000 // 8192
    F = np.fft.rfft(np.pad(x, (0, n0 - len(x))))
    F *= np.clip((4090 - np.arange(len(F)) * 8192 / n0) / 200, 0, 1)
    y = np.fft.irfft(np.pad(F, (0, n // 2 + 1 - len(F))), n) * n / n0
    y = y[:len(x) * 12000 // 8192 & ~1]
    r = np.minimum(1, np.minimum(np.arange(len(y)), np.arange(len(y))[::-1]) / 40)      # (from and to silence: no click)
    return np.round(y * r * 126 / abs(y).max()).astype(np.int8).tobytes()


def make(pool):
    """the data into the ROM's banks -> C text for ws/gen/levels.c. Writes ws/gen/looks.h"""
    def put(d):
        d += bytes(len(d) & 1)
        b, a = pool.put(len(d))
        pool.banks[b][a:a + len(d)] = d
        return b, a
    t = "const WsIcon __far ws_icons[] = {\n%s};\n" % "".join("    { %d, %d },\n" % put(d)[::-1] for d in icons())
    d, at = title()
    t += "const uint8_t ws_title_bank = %d;\nconst uint16_t ws_title_addr = %d;\n" % put(d)
    t += "const WsButton __far ws_buttons[] = { %s };\nconst uint8_t ws_button_n = %d;\n" % (", ".join("{ %d, %d, %d }" % b for b in at), len(at))
    a = Art()
    pause(a)
    over(a)
    t += "const uint8_t ws_over_bank = %d;\nconst uint16_t ws_over_addr = %d;\n" % put(a.d)
    s = [(put(r), len(r)) for r in (recording(*x) for x in SOUNDS)]
    t += "const WsSample __far ws_sfx[] = { %s };\n" % ", ".join("{ %d, %d, 0, %d, 0 }" % (p, p + n, b) for (b, p), n in s)
    (ROOT / "ws" / "gen" / "looks.h").write_text("/* Generated by ws/tools/looks.py - do not edit */\n" + "\n".join(a.h) + "\n", newline="\n")
    return t
