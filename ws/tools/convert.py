#!/usr/bin/env python3
"""WonderSwan Color level converter: everything a level shows, worked out at build time (ws/README.md).

Reads what the GBC game shows (its own level data, tiles, palettes and object tables) and writes it in the console's formats:
  tiles     4 bits a pixel. Screen 2 has the level, see-through where the GBC shows the sky; screen 1 the moving background
  uploads   by camera column: which tiles go where, planned over the whole level (tile memory: 1024)
  cells     each metatile's 4 screen words; a map of their numbers (not the collision map)
  sprites   each object: its 8 x 8 sprites with final words, per animation state
  colours   the background's palette by camera x: every trigger and fade
  logic     the objects the player can touch; beats: the song's hits by frame
Output: ws/gen/data.bin, ROM banks of 64 KB from bank 0 on, and ws/gen/levels.c, where everything is.
Usage: python ws/tools/convert.py [level ...]      (default: every level of the game)
"""
import hashlib
import json
import pickle
import functools
import re
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ws" / "tools"), str(ROOT / "tools")]
import numpy as np

import bg_stream as BS
import build_bg_tiles as BG
import gbc_sprites as GS
import gbc_tiles as GT
import looks
import music
import shades

OUT = ROOT / "ws" / "gen"
SPEED = 714
PLAYER_X = 64            # the player's place on the screen (ws/include/ws_level.h)
SCREEN_W = 224
VIEW_AHEAD = (SCREEN_W - PLAYER_X) // 16 + 2     # columns loaded past the camera's
AT_START = 16            # columns drawn at the start, before the picture moves
LIVE = 17                # columns a background tile keeps its place, from its loading
PLAYER_TILES = 4
COL_BREAKABLE = 0x16     # include/collision.h
ROWS = 64
BANK = 65536
FRAME_RATE = 12000 / 201        # ws/src/main.c: 201 lines a frame

# The background's palette, the same in every level: 0 see-through, 15 the sky (the backdrop's)
PAL = [None, "D", "K", "O", "G", "A", "P1", "P2", "W", "G18", "G9", "A2", "M", "Q", None, "S"]
# The sprites' (1..3 the player's colours: its pictures need no baking)
# 6..9: shades of his colours (shades.py OWN, start.c); the objects have palettes of their own
SPR = [None, "sSEC", "sPRI", "sK", "sW", "sGRN", None, None, None, None, "sLB", None, None, None]

ART = BS.Art()
SRC = GS.Sources()
GBVRAM = GS.gb_vram()


def tile_bytes(px):
    """64 pixels -> a tile: per row 4 bytes, bit planes 0..3"""
    return GT.gg_tile_bytes(px)


def hflip(px):
    return tuple(px[y * 8 + 7 - x] for y in range(8) for x in range(8))


def vflip(px):
    return tuple(px[(7 - y) * 8 + x] for y in range(8) for x in range(8))


def ws_colour(c):
    """CGB word -> 0RGB, 4 bits a channel"""
    r, g, b = [((c >> s & 31) * 15 + 15) // 31 for s in (0, 5, 10)]
    return r << 8 | g << 4 | b


def bake(px, p, solid=False):
    """the pixels of a GBC background tile with palette p. The sky's colour is see-through (solid: it stays)"""
    i = [PAL.index(s) if s != "S" or solid else 0 for s in GT.SRC[p]]
    return tuple(i[v] for v in px)


def spr_index(p, v):
    return SPR.index(GT.SPR_SRC[p][v]) if v else 0


# ---------------------------------------------------------------- colours (src/famidash_bg.c)
def c_table(text, name):
    a = text.index(name)
    return [int(v, 16) for v in re.findall(r"0x([0-9A-Fa-f]+)u", text[a:text.index("};", a)])]


def rgb(c):
    return [c & 31, c >> 5 & 31, c >> 10 & 31]


def word(ch):
    return ch[0] | ch[1] << 5 | ch[2] << 10


FB = (ROOT / "src" / "famidash_bg.c").read_text()
SHADES = [[int(v) for v in re.findall(r"\d+", row)] for row in
          re.findall(r"\{([\d, ]+)\},?\s*// SH_", FB[FB.index("shade_tab[10][32]"):])]
SKY = c_table((ROOT / "src" / "famidash_bg_tables.h").read_text(), "famidash_sky_table[64]")[::5]
OUTLINE = [int(v, 16) for v in re.findall(r"0x(..)", FB[FB.index("outline_nes_color[16]"):].split("};")[0])]
FADE = [18, 1, 30, 60, 120, 240, 600]        # frames by fade time (the 10 s one: 120 steps of 5)
ACCENT, ACCENT2 = 15 | 31 << 5, 31 << 5 | 31 << 10
SH = dict(DARKER=0, BORDER=1, BODY=2, G18=7, G9=8, G9D=9)


def shade(c, k):
    return word([SHADES[k][v] for v in rgb(c)])


def add_sky(a, b):
    return word([min(31, x + (y >> 2)) for x, y in zip(rgb(a), rgb(b))])


def outline_on(c, sky):
    if c == 0x8000:
        c = 0x7FFF
    return 0x8000 if min(rgb(c)) >= 25 and min(rgb(sky)) >= 25 else c


class Colours:
    """the CGB's 20 fading background colours and what follows from them, by source name"""
    def __init__(self, table):
        self.table = table
        self.target = dict(S=0, D=0, K=0, O=0x7FFF, A=0, P1=0, P2=0, P3=0, W=0x7FFF, G=0, G18=0, G9=0)

    def bg(self, i):
        c, t = self.table[i][0], self.target
        t["S"], t["D"], t["O"] = c, shade(c, 0), outline_on(t["O"], c)
        t["A"] = add_sky(ACCENT, c)
        t["P1"], t["P2"], t["P3"] = shade(c, SH["BORDER"]), shade(c, SH["BODY"]), shade(c, SH["BODY"])

    def ground(self, i):
        c, nes = self.table[i]
        self.target.update(G=c, G18=shade(c, SH["G18"]), G9=shade(c, SH["G9D"] if nes < 16 else SH["G9"]))


def derived(cur):
    out = dict(cur)
    s, o = rgb(cur["S"]), rgb(cur["O"])
    out["A2"] = add_sky(ACCENT2, cur["S"])
    out["Q"] = word([v >> 2 for v in s])
    out["T"] = cur["D"]
    out["M"] = word([min(31, (5 * a + 3 * b) >> 3) for a, b in zip(s, o)])
    return out


@functools.lru_cache(None)
def darker(top, above, f, plain):
    """0RGB for `f` of `top`: `plain`, unless it can hardly be told from `above`; then the nearest in its hue that can.
    Only 16 steps a channel (GBC: 32): rounded one by one, two shades often become the same colour and the picture
    between them is gone. As in the PC Engine version (there 8 steps)"""
    ch = lambda c: np.array([(c >> s & 15) * 17. for s in (8, 4, 0)])
    weight = np.array([.3, .59, .11])
    t, a = ch(top), ch(above)
    light = float(t @ weight)
    step = max(.08 * light, 1.5)
    if not above:
        return 0
    if a @ weight - ch(plain) @ weight >= step:
        return plain
    c = np.stack(np.meshgrid(*(np.arange(int(v) // 17 + 1) for v in a), indexing="ij"), -1).reshape(-1, 3)[:-1] * 17.
    ok = a @ weight - c @ weight >= step
    c = c[ok] if ok.any() else c
    tint = lambda v: v / (v.sum(-1, keepdims=True) + 30)
    far = ((c - t * f) ** 2).sum(1) / (light + 10) ** 2 + 12 * ((tint(c) - tint(t)) ** 2).sum(1)
    b = (c[far.argmin()] / 17).astype(int)
    return int(b[0]) << 8 | int(b[1]) << 4 | int(b[2])


def keep_shades(w):
    """16 colours: the background's and the ground's shades stay different, each darker than the last"""
    w = list(w)
    for names, k in ((("S", "P2", "P1"), (None, "BODY", "BORDER")), (("G", "G18", "G9"), (None, "G18", "G9D"))):
        at = [PAL.index(n) for n in names]
        for i in (1, 2):
            w[at[i]] = darker(w[at[0]], w[at[i - 1]], SHADES[SH[k[i]]][31] / 31, w[at[i]])
    s, d = PAL.index("S"), PAL.index("D")
    w[d] = darker(w[s], w[s], SHADES[SH["DARKER"]][31] / 31, w[d])
    return tuple(w)


def colour_track(level, objs, end_x):
    """[(camera x, 16 colours, the ground's 16)]"""
    lc = (ROOT / "src" / "level_colours.c").read_text()
    a = lc.index("%s_colours[]" % level)
    table = [(int(c, 16), int(n, 16)) for c, n in
             re.findall(r"\{ 0x(\w+)u, 0x(\w+) \}", lc[a:lc.index("};", a)])]
    assets = (ROOT / "src" / "assets.c").read_text()
    info = re.search(r"const Level level_%s = \{(.*?)\};" % level, assets, re.S).group(1)
    f = [v.strip() for v in info.split(",")]
    bg, g = int(f[-3]), int(f[-2])
    col = Colours(table)
    col.bg(bg)
    col.ground(g)
    cur = dict(col.target)
    start, left, total = dict(cur), 0, 1
    trig = sorted(((x, o, y) for x, y, o in objs if o >= 128), key=lambda t: t[0])     # (at one x: the level's order)

    def words():
        d = derived(cur)
        w = [ws_colour(d[s] & 0x7FFF) if s and d[s] != 0x8000 else 0 for s in PAL]
        # BG MODE B's shades of the background (the GBC's old ones), in the two places nothing shows
        o = list(w)
        o[PAL.index("P1")], o[PAL.index("P2")] = (ws_colour(shade(d["S"] & 0x7FFF, k)) for k in (4, 5))
        w, o = list(keep_shades(w)), keep_shades(o)
        w[0], w[14] = o[PAL.index("P1")], o[PAL.index("P2")]
        return (tuple(w), shades.ground_colours(d["G"] & 0x7FFF, ws_colour, darker))
    out = [(0,) + words()]
    fp, cam, k, frame, setup = 0, 0, 0, 0, 0
    while cam < end_x + 480:                # (the level's end: the camera stands, the fades go on)
        fp += SPEED
        cam = fp >> 8
        frame += 1
        hit = False
        while k < len(trig) and min(cam, end_x) + 160 >= trig[k][0]:
            x, o, y = trig[k]
            k += 1
            if o < 176:
                col.bg(o - 128)
            elif o < 192:
                col.target["O"] = cur["O"] = outline_on(SKY[OUTLINE[o - 176] & 63], col.target["S"])
                start["O"] = cur["O"]
                continue
            elif o < 240:
                col.ground(o - 192)
            else:
                continue
            hit = True
            t = FADE[y] if y < len(FADE) else FADE[0]
        if hit:
            start, left, total, setup = dict(cur), t, t, 2      # (famidash_bg_fade_step: 2 frames to set up)
        if setup:
            setup -= 1
        elif left:
            left -= 1
            for n, b in col.target.items():
                if b == 0x8000 or start[n] == 0x8000 or not left:
                    cur[n] = b
                else:
                    cur[n] = word([s + (e - s) * (total - left) // total for s, e in zip(rgb(start[n]), rgb(b))])
        if frame & 1 or not left:
            w = words()
            if w != out[-1][1:]:
                out.append((cam,) + w)
    return out


def sprite_colours():
    t = (ROOT / "src" / "graphics" / "gbc_palettes.c").read_text()
    t = re.sub(r"//[^\n]*", "", t[t.index("gbc_sprite_palettes[32]"):])
    c = [tuple(map(int, m)) for m in re.findall(r"RGB8\((\d+), (\d+), (\d+)\)", t)][:32]
    out = {}
    for p, names in GT.SPR_SRC.items():
        for v, n in enumerate(names):
            if n:
                out.setdefault(n, word([x >> 3 for x in c[p * 4 + v]]))
    return out


def sprite_palette():
    c = sprite_colours()
    return [ws_colour(c[s]) if s else 0 for s in SPR] + [0, 0]


GROUND = {2, 6, 136, 137, 1, 5}         # metatiles of ground: 136 and 137 its top edge, 1 and 5 its lower edge (hanging from above)


class Background:
    def __init__(self, name, cols, novel):
        art = ROOT / "levels" / "chr_data" / "game_art"
        ground = [p for p in GT.gb_tiles((art / "menu_ground_tiles.bin").read_bytes())]
        saws = GT.gb_tiles((art / "saw_anim_tiles.bin").read_bytes())[:3 * BG.SAW_TILES]
        big = any(m in BG.BIG_SAW_PARTS and m not in novel for c in cols for m in c)
        base = {}

        def saw_tile(t):
            return tuple(bake(saws[f * BG.SAW_TILES + t], 2 if t >= 48 else 0) for f in range(3))

        def look(m, c):
            """per quarter: (frames of baked pixels) or None (the backdrop), palette group"""
            if m in novel:
                d = novel[m]
                qs = d["cgb_at"][GT.at_index(d["cgb_at"], c)][1] if d.get("cgb_at") else d["cgb"]
                pal = d["pal_at"][GT.at_index(d["pal_at"], c)][1] if d.get("pal_at") else d["pal"]
                ps = GT.quarter_pals(pal)
                out = []
                for q, p in zip(qs, ps):
                    if not q:
                        out.append(None)
                    elif GT.is_spin(q):
                        out.append((tuple(bake(f, p) for f in q), 0))
                    else:
                        out.append(((bake(q, p),), 0))
                return out
            if m not in base:
                ps = GT.quarter_pals(GT.FD_PAL[m])
                out = [None if q is None else ((bake(q, ps[i]),), 0)
                       for i, q in enumerate(BS.quarters(ART, name, m, 1, big))]
                st = BG.SAW_METATILES.get(m)
                if st and (m != BG.SAW_CENTER_MT or big):
                    out = [(saw_tile(t), 0) if t is not None else None for t in st]
                base[m] = out
            return base[m]

        def cell(m, c, r):
            if m in GROUND and m not in novel:
                col = list(cols[c]) + [136]             # how far from its edge
                is_ = lambda y: 0 <= y < len(col) and col[y] in GROUND and col[y] not in novel
                a = b = r
                while is_(a) and col[a] not in (136, 137):
                    a -= 1
                while is_(b) and col[b] not in (1, 5):
                    b += 1
                return shades.ground(c, r - a, False) if is_(a) else shades.ground(c, b - r, True) if is_(b) else shades.ground(c, 2, False)
            return [(q[0], q[1], 0) if q else (("sky",), 0, 0)
                    for i, q in enumerate(look(m, c))]
        # cells[c][r]: 4 x (frames, palette group, flips) with r 0..64 (64: the ground row)
        self.cells = [[cell(col[r] if r < ROWS else 136, c, r) for r in range(ROWS + 1)] for c, col in enumerate(cols)]
        # cells with a second look, by column: (c, r, 0: fading object (faded) / 1: brick (broken: the sky), its cell)
        self.swaps = []
        for c, col in enumerate(cols):
            for r, m in enumerate(col):
                d = novel.get(m, {})
                if d.get("hide") is not None:
                    self.swaps.append((c, r, 0, cell(d["hide"], c, r)))
                elif d.get("col") == COL_BREAKABLE:
                    self.swaps.append((c, r, 1, cell(0, c, r)))


class Space:
    """VRAM tiles: places; by column intervals"""
    def __init__(self, first, end, order):
        self.free_at = {t: -1 for t in range(first, end)}
        self.order = order

    def take(self, a, b, need=1):
        for t in self.order:
            if t in self.free_at and self.free_at[t] < a and (need == 1 or self.free_at.get(t + 1, 1 << 30) < a):
                for i in range(need):
                    self.free_at[t + i] = b
                return t
        return None


def intervals(uses, before, after, gap):
    """columns -> [(first, last)] a tile stays loaded"""
    out = []
    for c in sorted(uses):
        a, b = c - before, c + after
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(b, out[-1][1])
        else:
            out.append([a, b])
    return out


def close_sky(cells, wall):
    """The sky's colour is see-through only where it is open sky: enclosed in an object (the lines inside big blocks, the end
    wall, from column `wall` on), or in lines of 1 or 2 pixels (between bricks, in grids), it stays that colour, as on the GBC. Changes cells[column][row], 4 (frames, group, flips) each"""
    w, h = len(cells), len(cells[0])
    free = np.zeros((h * 16, w * 16), bool)         # the sky's colour
    seen = np.zeros_like(free)                      # ... open
    flip = (lambda a: a, lambda a: a[:, ::-1], lambda a: a[::-1], lambda a: a[::-1, ::-1])
    memo = {}
    for c, col in enumerate(cells):
        for r, q in enumerate(col):
            for i, (frames, _, fl) in enumerate(q):
                y, x = r * 16 + (i >> 1) * 8, c * 16 + (i & 1) * 8
                if frames[0] == "sky" or not any(frames[0]):
                    free[y:y + 8, x:x + 8] = seen[y:y + 8, x:x + 8] = True
                else:
                    if (frames[0], fl) not in memo:
                        memo[frames[0], fl] = flip[fl](np.array(frames[0]).reshape(8, 8) == 0)
                    free[y:y + 8, x:x + 8] = memo[frames[0], fl]
    seen[0] |= free[0]
    air = seen.copy()
    seen[:, wall * 16:] = False
    inside = free.copy()
    inside[:, wall * 16:] = False
    # the open sky spreads: along rows and columns in turn until nothing changes
    def sweep(a, b):
        """in every run of a's along the rows, all are set if one of b is"""
        s = np.cumsum(np.concatenate([np.ones((a.shape[0], 1), bool), ~a], 1), 1)[:, 1:]    # the run's number
        s = s + np.arange(a.shape[0])[:, None] * (a.shape[1] + 2)
        hit = np.zeros(a.shape[0] * (a.shape[1] + 2) + 2, bool)
        hit[s[b]] = True
        return hit[s] & a
    def spread(a, dy, dx, grow):
        """a with its neighbours on one side: with any of them (grow) or only where they are all set"""
        b = np.full_like(a, not grow)
        h_, w_ = a.shape
        b[max(dy, 0):h_ + min(dy, 0), max(dx, 0):w_ + min(dx, 0)] = a[max(-dy, 0):h_ + min(-dy, 0), max(-dx, 0):w_ + min(-dx, 0)]
        return a | b if grow else a & b
    wide = inside                                   # where 3 x 3 pixels fit
    for d in ((1, 0), (1, 0), (0, 1), (0, 1)):
        wide = spread(wide, *d, False)
    for d in ((-1, 0), (-1, 0), (0, -1), (0, -1)):
        wide = spread(wide, *d, True)
    seen &= wide
    n = -1
    while n != seen.sum():
        n = seen.sum()
        seen = sweep(wide, seen)
        seen = sweep(wide.T, seen.T).T
    for _ in range(3):                              # and into the corners
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            seen = spread(seen, *d, True) & inside
    closed = free & ~seen & ~air
    done = {}
    for c, col in enumerate(cells):
        for r, q in enumerate(col):
            if not closed[r * 16:r * 16 + 16, c * 16:c * 16 + 16].any():
                continue
            q = list(q)
            for i, (frames, g, fl) in enumerate(q):
                y, x = r * 16 + (i >> 1) * 8, c * 16 + (i & 1) * 8
                m = closed[y:y + 8, x:x + 8]
                if m.any() and len(frames) == 1:    # (turning ones: their holes stay open)
                    k = (frames[0], fl, m.tobytes())
                    if k not in done:
                        t = flip[fl](m).reshape(64)
                        done[k] = (tuple(PAL.index("S") if t[j] else v for j, v in enumerate(frames[0])),)
                    q[i] = (done[k], g, fl)
            col[r] = tuple(q)


SQUARES, SQUARE_MAPS = shades.squares()
SKY_TILES = len(SQUARES)                # the moving background's pattern: at the end of the tiles
SKY_AT = 1024 - SKY_TILES
BLANK_TILE = SKY_AT - 1


def sky_tiles():
    look = (0, 0, PAL.index("P2"), PAL.index("P1"))
    return b"".join(tile_bytes([look[v] for v in t]) for t in SQUARES)


def sky_maps():
    """the background's 32 x 32 map words, and mirrored"""
    return b"".join(struct.pack("<H", mapword(SKY_AT + (v & 1023)) | v & 0xC000) for m in SQUARE_MAPS for v in m)


def fixed_tiles():
    """the tiles every level keeps loaded behind the player's (ws/include/ws_level.h FIX_*): 0-9 % A T E M P, the death effect's 8,
    a checkpoint's 4"""
    font = GT.c_bytes((ROOT / "src" / "graphics" / "Font.c").read_text(), "FontPusab")
    out = []
    for g in [3 + k for k in range(10)] + [1] + [13 + ord(c) - 65 for c in "ATEMP"]:
        out.append(tile_bytes([spr_index(7, v) for v in GT.gb_tiles(font[g * 16:g * 16 + 16])[0]]))
    for k in range(8):
        px = [spr_index(0, v) for r in GS.pair_pixels(GBVRAM, (0, SRC.death[0] + 2 * k, 0, 0, 0)) for v in r]
        assert not any(px[64:])
        out.append(tile_bytes(px[:64]))
    d = GT.gb_tiles(GT.c_bytes((ROOT / "src/graphics/pause_button_tiles.c").read_text(encoding="utf8"), "checkpoint_diamond_tiles[64] ="))
    out += [tile_bytes([spr_index(1, v) for v in t]) for t in d[:4]]
    # the end wall's glow and particles: 14 pairs
    for k in range(14):
        px = [spr_index(7, v) for r in GS.pair_pixels(GBVRAM, (0, 36 + 2 * k, 7, 0, 0)) for v in r]
        out += [tile_bytes(px[:64]), tile_bytes(px[64:])]
    return out


FIXED = fixed_tiles()


def end_particles():
    """128 steps of 16 particles: y, how far from the wall, two sprite words (ws/src/end.c), 0: nothing there"""
    v = re.search(r"end_particle_steps\[[^=]*=\s*\{(.*)\};", (ROOT / "src" / "graphics" / "end_particles.c").read_text(), re.S)[1]
    v = [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", re.sub(r"//[^\n]*|/\*.*?\*/", "", v))]
    assert len(v) == 128 * 16 * 4
    d = b""
    for i in range(0, len(v), 4):
        fl, t = v[i + 3] >> 5 & 3, 28 + v[i + 2] - 36
        w = [mapword(PLAYER_TILES + t + (h ^ (fl >> 1)), fl) | 0x2000 if any(FIXED[t + (h ^ (fl >> 1))]) else 0 for h in (0, 1)]
        d += struct.pack("<BBHH", v[i], v[i + 1], *w)
    return d


def mapword(t, fl=0, pal=0):
    """a screen's map word: tile, palette, flips (1: across, 2: upside down; from 16 on: the palette)"""
    return t & 511 | (pal | fl >> 4) << 9 | (t >> 9) << 13 | (fl & 3) << 14


def convert(name):
    data = ROOT / "levels" / "level_data"
    raw = (data / (name + ".bin")).read_bytes()
    cols = [list(raw[i:i + ROWS]) for i in range(0, len(raw), ROWS)]
    novel = {int(k): v for k, v in json.loads((data / (name + "_novel.json")).read_text()).items()}
    objs = GS.level_object_list(name)
    end_x = (len(cols) - 10) * 16            # (gameplay.c: the camera's last x)
    n_real = len(cols)
    while len(cols) < n_real + 3:            # the screen is wider than the GBC's: more of the end wall
        cols.append(list(cols[-1]))
    bg = Background(name, cols, novel)
    before = [[tuple(q) for q in col] for col in bg.cells]
    close_sky(bg.cells, n_real - 3)
    bg.cells = [[tuple(q) for q in col] for col in bg.cells]
    none = ((("sky",), 0, 0),) * 4
    swapped = [[none, tuple(q), none] for _, _, _, q in bg.swaps]
    gda = shades.shade_map(bg.cells, before)
    shades.shade_map(swapped, [list(c) for c in swapped])
    bg.swaps = [(c, r, k, s[1]) for (c, r, k, _), s in zip(bg.swaps, swapped)]
    w = len(cols)
    top = min(next(r for r in range(ROWS) if any(col[r] for col in cols)), 48)

    # ------------ sprites: what each object shows per state: [(dx, dy, key)]
    deco_ids = SRC.deco_of
    assets = (ROOT / "src" / "assets.c").read_text()
    flags = int(re.search(r"const Level level_%s = \{(.*?)\};" % name, assets, re.S).group(1).split(",")[-1].strip() or 0)
    rings = flags & 2
    O = SRC.obj

    def views(o):
        """(kind, [state: [(dx, dy, key)]])"""
        k = GS.Sources.key
        if o in (O["OBJ_COIN1"], O["OBJ_COIN2"], O["OBJ_COIN3"]):
            L, R, X = (0, 2, 4, 6, 7, 9), (1, 3, 5, None, 8, 10), (0, 0, 0, 4, 0, 0)
            st = []
            for f in range(6):
                s = [(X[f], 0, (1, SRC.coin_base + 2 * L[f], 3, 0, 0))]
                if R[f] is not None:
                    s.append((8, 0, (1, SRC.coin_base + 2 * R[f], 3, 0, 0)))
                st.append(s)
            return 3 + (O["OBJ_COIN1"], O["OBJ_COIN2"], O["OBJ_COIN3"]).index(o), st + [[]]       # (the last: taken)
        if o in (O["OBJ_MINI_PORTAL"], O["OBJ_GROW_PORTAL"]):
            g = o == O["OBJ_GROW_PORTAL"]
            A, B = SRC.mini_a, SRC.mini_b
            mx, my, mt = (0, 8, -8, 0, 8, 0, 8), (0, 0, 16, 16, 16, 32, 32), (A, B, B + 2, B + 4, B + 6, A, B)
            return 0, [[(mx[i] + 8 * g, my[i], (0, mt[i], 1 if g else 4, 0, int(i >= 5))) for i in range(7)]]
        if o in (O["OBJ_MIRROR_PORTAL"], O["OBJ_MIRROR_EXIT"]):
            t = SRC.base + SRC.mirror[0 if o == O["OBJ_MIRROR_PORTAL"] else 1]
            return 0, [[(8 * i, 16 * r, (0, t + (8 if r == 1 else 0) + 2 * i, 6, 0, int(r == 2)))
                        for r in range(3) for i in range(4)]]
        if 16 <= o <= 19:
            p, fy, b = 3 if o >= 18 else 2, int(o in (17, 19)), SRC.base + 36
            return 0, [[(8 * i, 0, (0, b + 2 * min(i, 5 - i), p, int(i > 2), fy)) for i in range(6)]]
        if o < 38:
            n = SRC.table[o]
            if not n:
                return None
            items = SRC.meta[n]
            if SRC.anim_kind[o]:
                ax = SRC.anim_x[o]
                t = [(0, SRC.base + items[0][2]), (0, SRC.base + items[1][2]), (1, ax), (1, ax + 2)]
                st = []
                for f in range(4):
                    s = []
                    for i, (bank, tl) in enumerate((t[f], t[(f + 1) & 3])):
                        s.append((8 * i, 0, k(tl, items[i][3] & ~8 | (8 if bank else 0))))
                    if rings and o in (O["OBJ_ORB_YELLOW"], O["OBJ_ORB_BLUE"], O["OBJ_ORB_PINK"]):
                        s += [(0, 0, (1, 126, 7, 0, 0)), (8, 0, (1, 126, 7, 1, 0))]
                    st.append(s)
                return 2, st
            wide = {2: 2, 6: 2, 9: 3}[len(items)]
            return 0, [[(8 * (i % wide), 16 * (i // wide), k(SRC.base + it[2], it[3])) for i, it in enumerate(items)]]
        n = deco_ids.get(o)
        if not n:
            return None
        count, width, xs, ys, tiles, props = SRC.deco[n]
        return 1, [[(xs[i], ys[i], k(s[tiles[i] // 2], props[i] | 8)) for i in range(count)] for s in SRC.deco_sets]

    tiles_s, tile_s = [], {}

    def sprite_tile(px):
        """(number, flips) of a sprite tile, None: empty"""
        if not any(px):
            return None
        for f, g in ((0, lambda p: p), (1, hflip), (2, vflip), (3, lambda p: vflip(hflip(p)))):
            v = tuple(g(px))
            if v in tile_s:
                return tile_s[v], f
        tile_s[tuple(px)] = len(tiles_s)
        tiles_s.append(tuple(px))
        return tile_s[tuple(px)], 0

    def split(s, o):
        """[(dx, dy, key)] -> [(dx, dy, tile, flips and palette)]: 8 x 8, shaded (shades.py)"""
        pic = {}
        for dx, dy, key in reversed(s):
            for y, r in enumerate(GS.pair_pixels(GBVRAM, key)):
                pic.update({(dx + x, dy + y): (v, key[2]) for x, v in enumerate(r) if v})
        if not pic:
            return []
        own = o in deco_ids
        if own:
            pic = shades.deco(pic, deco_ids[o])
        elif o in COINS:
            pic = shades.coin(pic)
        elif o in ORBS:
            pic = shades.orb(pic)
        elif o < 38 and SRC.anim_kind[o]:
            pic = shades.pad(pic)
        else:
            if o in (O["OBJ_MIRROR_PORTAL"], O["OBJ_MIRROR_EXIT"]):
                pic = {k: (3 if v > 1 and o == O["OBJ_MIRROR_EXIT"] else min(v, 2), p) for k, (v, p) in pic.items()}
            pic = shades.portal(pic)
        out = []
        for dx, dy, px, pal in shades.cut(pic, own):
            t, f = sprite_tile(px)
            out.append((dx, dy, t, f | pal << 4))
        return out
    COINS = [O["OBJ_COIN1"], O["OBJ_COIN2"], O["OBJ_COIN3"]]
    ORBS = [O["OBJ_ORB_YELLOW"], O["OBJ_ORB_BLUE"], O["OBJ_ORB_PINK"]]
    shown = []
    for x, y, o in sorted(objs, key=lambda t: t[0]):
        if o >= 128 or o == O["OBJ_LEVEL_END"]:
            continue
        v = views(o)
        if v:
            shown.append((x, y, v[0], [split(s, o) for s in v[1]], o))
    # by camera column (the camera is at the player's x): on the screen from x - (SCREEN_W - PLAYER_X) - 8 to x + PLAYER_X + 32
    # (until the camera is at PLAYER_X the picture stands)
    came = lambda x: 0 if x < SCREEN_W + 24 else (x - (SCREEN_W - PLAYER_X) - 8) // 16
    use = {}
    for x, y, kind, st, o in shown:
        for s in st:
            for _, _, t, _ in s:
                use.setdefault(t, set()).add(x)
    spr_iv = {}
    for t, xs in use.items():
        iv = []
        for x in sorted(xs):
            a, b = came(x) - 2, (x + PLAYER_X + 32) // 16 + 1
            if iv and a <= iv[-1][1] + 2:
                iv[-1][1] = max(iv[-1][1], b)
            else:
                iv.append([a, b])
        spr_iv[t] = iv

    # ------------ background tiles
    tile_no, tiles = {("sky",): 0}, [("sky",)]

    def tile_of(frames, fl):
        """(number, flips) of a tile: one of its flipped versions may be there already"""
        if frames[0] != "sky" and not any(any(f) for f in frames):
            frames = ("sky",)
        if frames in tile_no:
            return tile_no[frames], fl
        for f, g in ((1, hflip), (2, vflip), (3, lambda px: vflip(hflip(px)))):
            v = tuple(g(px) for px in frames)
            if v in tile_no:
                return tile_no[v], fl ^ f
        tile_no[frames] = len(tiles)
        tiles.append(frames)
        return tile_no[frames], fl
    cellt, use = [], {}
    for c, col in enumerate(bg.cells):
        out = []
        for r in range(top, ROWS + 1):
            q4 = tuple(tile_of(frames, fl | g << 4) for frames, g, fl in col[r])
            for t, _ in q4:
                use.setdefault(t, set()).add(c)
            out.append(q4)
        cellt.append(out)
    swapt = []
    for c, r, kind, q in bg.swaps:
        q4 = [tile_of(frames, fl | g << 4) for frames, g, fl in q]
        for t, _ in q4:
            use.setdefault(t, set()).add(c)
        swapt.append((c, r, kind, q4))
    tile_iv = {t: intervals(u, 0, LIVE - 1, 2) for t, u in use.items() if t}
    first_spr = PLAYER_TILES + len(FIXED)
    spr = Space(first_spr, 512, range(first_spr, 512))
    place_s = {}
    for a, b, t in sorted((max(a, 0), b, t) for t, iv in spr_iv.items() for a, b in iv):
        s = spr.take(a, b)
        if s is None:
            raise SystemExit("%s: no room for sprites at column %d" % (name, a))
        place_s.setdefault(t, []).append((a, b, s))
    spr_top = max([first_spr - 1] + [s for v in place_s.values() for _, _, s in v]) + 1
    bgs = Space(spr_top, BLANK_TILE, list(range(512, BLANK_TILE)) + list(range(511, spr_top - 1, -1)))
    place_t = {0: [(-99, 1 << 30, BLANK_TILE)]}
    most_t = 0
    for a, b, t in sorted((max(a, 0), b, t) for t, iv in tile_iv.items() for a, b in iv):
        s = bgs.take(a, b)
        if s is None:
            raise SystemExit("%s: no room for background tiles at column %d" % (name, a))
        most_t = max(most_t, s - 511)
        place_t.setdefault(t, []).append((a, b, s))

    def at(places, c):
        return next(s for a, b, s in places if a <= c <= b)

    # ------------ uploads by camera column: (kind, place, data[, last column])
    ups = {}
    for t, pl in place_t.items():
        fr = tiles[t]
        if fr[0] == "sky":
            continue
        for a, b, s in pl:
            col = 0 if a < AT_START else a - VIEW_AHEAD
            ups.setdefault(col, []).append((1 if len(fr) == 1 else 3, s, b"".join(tile_bytes(f) for f in fr), b))
    for t, pl in place_s.items():
        for a, b, s in pl:
            ups.setdefault(a, []).append((1, s, tile_bytes(tiles_s[t]), 0))
    anim_free, anim_peak, offs = {k: -1 for k in range(256)}, 0, {}
    rec, rec_n = [], []                      # (kind, number, place, data): 0 load, 1 load, animated from now on, 2 no longer
    for col in range(max(ups) + LIVE + 2):
        rec += [(2, k, 0, None) for k in offs.get(col, [])]
        plain = sorted((u for u in ups.get(col, []) if u[0] == 1), key=lambda u: u[1])
        i = 0
        while i < len(plain):                # places one after the other: one load
            j = i + 1
            while j < len(plain) and plain[j][1] == plain[j - 1][1] + 1 and plain[j][1] != 512:
                j += 1
            rec.append((0, 0, plain[i][1], b"".join(u[2] for u in plain[i:j])))
            i = j
        for u in ups.get(col, []):
            if u[0] == 3:
                k = next(k for k in anim_free if anim_free[k] < col)
                end = max(u[3] - VIEW_AHEAD + 1, col + 1)
                anim_free[k] = end
                anim_peak = max(anim_peak, k + 1)
                offs.setdefault(end, []).append(k)
                rec.append((1, k, u[1], u[2]))
        rec_n.append(len(rec))
    peak = max([rec_n[0] and 0] + [sum(len(d or b"") for _, _, _, d in rec[a:b]) // 32 for a, b in zip(rec_n, rec_n[1:])])

    # ------------ cells: their words, the map of their numbers
    cell_no, vmap = {}, []
    for c, col in enumerate(cellt):
        ids = []
        for q4 in col:
            m = tuple(mapword(at(place_t[t], c), f) for t, f in q4)
            ids.append(cell_no.setdefault(m, len(cell_no)))
        vmap.append(struct.pack("<%dH" % len(ids), *[i * 8 for i in ids]))
    cells = b"".join(struct.pack("<4H", *m) for m in cell_no)
    assert len(cells) <= BANK, "%s: %d different cells" % (name, len(cell_no))
    swaps = b""
    for c, r, kind, q4 in swapt:
        a = [mapword(at(place_t[t], c), f) for t, f in cellt[c][r - top]]
        b = [mapword(at(place_t[t], c), f) for t, f in q4]
        swaps += struct.pack("<HBB8H", c, r, kind, *a, *b)
    swaps += struct.pack("<HBB8H", 0x7000, 0, 0, *[0] * 8)

    # ------------ the objects' drawing: lists of (dx, dy, word), per object its lists by state
    defs, items_at, def_at = bytearray(), {}, {}

    def items(lst):
        b = struct.pack("<H", len(lst)) + b"".join(struct.pack("<bbH", dx, dy, mapword(t, f) | 0x2000) for dx, dy, t, f in lst)
        if b not in items_at:
            items_at[b] = len(defs)
            defs.extend(b)
        return items_at[b]
    inst = [[], []]                          # what the player uses first (32 sprites a line), then decorations
    for x, y, kind, st, o in shown:
        cx = came(x)
        ptrs = [items([(dx, dy, at(place_s[t], cx), f) for dx, dy, t, f in s]) for s in st]
        if len(set(ptrs)) == 1:
            kind, ptrs = 0, ptrs[:1]
        key = (kind, tuple(ptrs))
        if key not in def_at:
            def_at[key] = len(def_at)
        inst[SRC.deco_of.get(o) is not None].append((x, y, key))

    # ------------ the rest
    logic = b"".join(struct.pack("<HHBB", x, y, o, 0) for x, y, o in sorted(objs, key=lambda t: t[0])
                     if o < 38 and o != O["OBJ_LEVEL_END"] or o in (O["OBJ_MIRROR_PORTAL"], O["OBJ_MIRROR_EXIT"]))
    n_logic = len(logic) // 6
    logic += b"\xff" * 6
    pal = colour_track(name, objs, end_x)
    song = level_song(name)
    beats = beat_list(song, song_hz(song)) if song else b"\xff\xff\0"
    lc = (ROOT / "src" / "level_collision.c").read_text()
    saws = int(re.search(r"\{ level_col_%s, \w+, \d+, \d+, (\d)," % name, lc).group(1))     # (bg_level_info)
    print("%s: %d cells with GDA's pieces; %d columns, top row %d; background: %d tiles (%d animated, at most %d at once), %d at once in the second half, "
          "%d different cells; sprites: %d tiles, up to %d; %d objects, %d touchable; most tiles a column: %d; colour steps %d%s"
          % (name, gda, w, top, len(tiles), sum(len(t) > 1 for t in tiles), anim_peak, most_t, len(cell_no), len(tiles_s), spr_top,
             len(shown), n_logic, peak, len(pal), "; mirrored sections" if any(o == O["OBJ_MIRROR_PORTAL"] for _, _, o in objs) else ""))
    return dict(name=name, w=w, end_x=end_x, top=top, flags=flags, saws=saws, song=song, rec=rec, rec_n=rec_n, cells=cells, vmap=vmap,
                map=[bytes(c) for c in cols], n_swap=len(swapt), swaps=swaps, inst=inst, defs=bytes(defs), def_at=def_at,
                logic=logic, n_logic=n_logic, pal=pal, beats=beats, coltab=bytes(collision_table(novel)))


def collision_table(novel):
    t = None
    for f in ("famidash_metatiles_dmg.c", "famidash_metatiles.c"):
        text = (ROOT / "include" / f).read_text()
        if "famidash_metatile_collision[" in text:
            t = text
            break
    hdr = (ROOT / "include" / "collision.h").read_text()
    names = {n: int(v, 16) for n, v in re.findall(r"#define (COL_\w+)\s+(0x[0-9A-Fa-f]+)", hdr)}
    a = t.index("famidash_metatile_collision[")
    body = re.sub(r"//[^\n]*|/\*.*?\*/", "", t[t.index("{", a) + 1:t.index("};", a)], flags=re.S)
    vals = [eval(v, {}, names) for v in (s.strip() for s in body.split(",")) if v]
    vals += [0] * (256 - len(vals))
    for m, d in novel.items():
        vals[m] = d["col"]
    return vals


def level_song(name):
    """the level's song (include/furnace_songs.h, the order of src/assets.c game_levels), None: it has none"""
    text = (ROOT / "src" / "assets.c").read_text()
    order = re.findall(r"&level_(\w+)", text.split("game_levels[] = {")[1].split("};")[0])
    songs = re.search(r"FUR_LEVEL_SONGS \{ (.*?) \}", (ROOT / "include" / "furnace_songs.h").read_text()).group(1).split(", ")
    s = songs[order.index(name)][4:].lower()
    return None if s == "none" else s


def beat_list(name, hz):
    """the song's hits as (frame, code) from src/furnace/furnace_beats_*.c (ticks: ~59.7 a second)"""
    for f in sorted((ROOT / "src" / "furnace").glob("furnace_beats_*.c")):
        t = f.read_text()
        m = re.search(r"fbeats_%s\[\] = \{(.*?)\};" % name, t, re.S)
        if m:
            v = [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", m.group(1))]
            out, now = [], 0
            for d, c in zip(v[::2], v[1::2]):
                now += d
                if 1 <= c <= 3:
                    out.append((round(now * FRAME_RATE / hz), c))
            return b"".join(struct.pack("<HB", a, c) for a, c in out) + b"\xff\xff\0"
    raise SystemExit("no beats for " + name)


def song_hz(name):
    """ticks a second (the .fur's own rate)"""
    import zlib
    for f in (ROOT / "music" / "Furnace").glob("*.fur"):
        i = re.sub(r"[^a-z0-9]", "", f.stem.lower())
        if ("s" + i if i[0].isdigit() else i) == name:
            return struct.unpack_from("<f", zlib.decompress(f.read_bytes()), 44)[0]
    raise SystemExit("no song " + name)


def player_images():
    """the player's pictures as tiles by id (gameplay.c PL_*), then all again for flipped gravity"""
    text = (ROOT / "src" / "sprites" / "cube_icon_frames.c")
    if not text.exists():
        text = next((ROOT / "src").rglob("cube_icon_frames.c"))
    fr = GT.c_bytes(text.read_text(), "cube_icon_frames")
    mc = GT.c_bytes(next((ROOT / "src").rglob("mini_cube_frames.c")).read_text(), "mini_cube_frames")
    blank = tuple([0] * 64)

    def image(k, src=fr, n=4):
        return GT.gb_tiles(src[k * 64:k * 64 + 16 * n])

    def turn(im):               # half a turn: left pair (0, 1), right pair (2, 3)
        return [hflip(vflip(im[i])) for i in (3, 2, 1, 0)]

    def flip_y(im):
        return [vflip(im[i]) for i in (1, 0, 3, 2)]
    im = {}
    for s in range(24):
        im[s], im[s + 24] = image(s), turn(image(s))
        im[128 + s], im[152 + s] = image(55 + s), turn(image(55 + s))
    for k in range(31):
        im[64 + k] = image(24 + k)
    for k in range(5):
        im[192 + k] = image(79 + k)

    # the ship's spin into the end wall, 15 degrees a step (gameplay.c ship_spin_img)
    for s in range(24):
        k = (15, 10, 5, 0, 31, 32, 33, 34, 35, 30, 25, 20)[s % 12]
        t = image(24 + k if k < 31 else 100 + k - 31)
        im[95 + s] = turn(t) if (s % 12 >= 9) != (s >= 12) else t

    def mini(t):                # one 8 x 8 image in the top half
        return [t, blank, blank, blank]
    for k in range(16):
        t = image(84 + k)[0]
        im[200 + k] = mini(t)
        if 5 <= k < 13:
            im[243 + k - 5] = mini(hflip(vflip(t)))
        elif k >= 13:
            im[240 + k - 13] = mini(hflip(t))
    n_mc = len(mc) // (33 * 12)
    for k in range(12):
        t = GT.gb_tiles(mc[(32 * 12 + k) * n_mc:(32 * 12 + k) * n_mc + 16])[0]
        im[216 + k], im[228 + k] = mini(t), mini(hflip(vflip(t)))
    for s in range(12):         # the mini ship's, 30 degrees a step (mini_spin_img)
        k = (2, 0, 16, 17, 18, 4)[s % 6]
        t = image(84 + k if k < 16 else 105 + k - 16)[0]
        im[176 + s] = mini(hflip(vflip(t)) if (s % 6 == 5) != (s >= 6) else t)
    out = bytearray()
    for g in range(2):
        for i in range(256):
            m = im.get(i, [blank] * 4)
            tilted = 64 <= i < 128 or 176 <= i < 188 or 192 <= i < 197 or 200 <= i < 205 or 213 <= i < 216 or 240 <= i < 243
            if g & 1 and tilted:
                m = flip_y(m)
            out += b"".join(tile_bytes(x) for x in m)
    return bytes(out)


class Pool:
    """ROM banks of 64 KB filled with pieces; the same bytes are stored once"""
    def __init__(self):
        self.want, self.at, self.banks = {}, {}, []

    def add(self, d):
        assert len(d) <= BANK
        self.want[d] = 1
        return d

    def put(self, n):
        """room for n bytes -> (bank, address)"""
        n += n & 1
        for b, k in enumerate(self.banks):
            if len(k) + n <= BANK:
                break
        else:
            b = len(self.banks)
            self.banks.append(bytearray())
        k = self.banks[b]
        a = len(k)
        k.extend(bytes(n))
        return b, a

    def place(self):
        for d in sorted(self.want, key=len, reverse=True):
            if d not in self.at:
                b, a = self.at[d] = self.put(len(d))
                self.banks[b][a:a + len(d)] = d


def one_level(n):
    import contextlib
    import io
    s = io.StringIO()
    with contextlib.redirect_stdout(s):
        r = convert(n)
    return r, s.getvalue()


def level_kept(n):
    """one_level, kept in ws/gen until something it comes from changes"""
    h = hashlib.sha256(Path(__file__).read_text().split("\ndef level_kept(")[0].encode())
    data = ROOT / "levels" / "level_data"
    for f in sorted([f for d, p in ((ROOT / "src", "**/*.c"), (ROOT / "include", "*.h"), (ROOT / "tools", "*.py"), (ROOT / "ws/art", "*.*")) for f in d.glob(p)] +
                    [ROOT / "ws/tools" / (m + ".py") for m in ("shades", "looks", "shared", "gbc_tiles")] +
                    [f for f in data.glob(n + "*") if f.is_file()]):
        h.update(f.name.encode() + f.read_bytes())
    f = OUT / ("level_%s.bin" % n)
    if f.exists():
        d = f.read_bytes()
        if d[:32] == h.digest():
            return pickle.loads(d[32:])
    r = one_level(n)
    f.write_bytes(h.digest() + pickle.dumps(r))
    return r


def level_data(L, pool, base):
    """what stays in the ROM window while a level plays (struct WsLevel's pointers): its bytes at address base of a bank"""
    d, at = bytearray(), {}

    def put(name, b):
        at[name] = base + len(d)
        d.extend(b + bytes(len(b) & 1))
    put("recn", struct.pack("<%dH" % len(L["rec_n"]), *L["rec_n"]))
    put("logic", L["logic"])
    put("beats", L["beats"])
    put("coltab", L["coltab"])
    put("swaps", L["swaps"])
    put("vcol", b"".join(struct.pack("<HH", pool.at[c][1], pool.at[c][0]) for c in L["vmap"]))
    put("mcol", b"".join(struct.pack("<HH", pool.at[c][1], pool.at[c][0]) for c in L["map"]))
    put("defs", L["defs"])
    ptr = {}
    for (kind, ptrs), _ in L["def_at"].items():
        ptr[kind, ptrs] = base + len(d)
        d.extend(struct.pack("<%dH" % len(ptrs), *[at["defs"] + p for p in ptrs]))
    for name, part in zip(("obj", "deco"), L["inst"]):
        put(name, b"".join(struct.pack("<HHHH", x, y, ptr[key], key[0]) for x, y, key in part) + struct.pack("<4H", 0x7000, 0, 0, 0))
    grounds = list(dict.fromkeys(v for _, _, v in L["pal"]))
    put("ground", b"".join(struct.pack("<16H", *g) for g in grounds))
    where = {v: i for i, v in enumerate(grounds)}
    put("pal", b"".join(struct.pack("<18H", x, *p, at["ground"] + 32 * where[g]) for x, p, g in L["pal"]) + struct.pack("<18H", 0xFFFF, *[0] * 17))
    return bytes(d), at


def main():
    text = (ROOT / "src" / "assets.c").read_text()
    order = re.findall(r"&level_(\w+)", text.split("game_levels[] = {")[1].split("};")[0])
    names = sys.argv[1:] or [n for n in order if not re.fullmatch(r"test\d*", n)]
    OUT.mkdir(parents=True, exist_ok=True)
    pool = Pool()
    with ProcessPoolExecutor(5) as ex:
        levels = []
        for r, s in ex.map(level_kept, names):
            print(s, end="", flush=True)
            levels.append(r)
    # the Game Boy's songs by number, for its menus' code: the levels' first, then the menus' and the rest
    fur = (ROOT / "include" / "furnace_songs.h").read_text()
    ids = [n.lower() for n, v in re.findall(r"#define FUR_(\w+) (\d+)\n", fur)[2:]]
    titles = re.findall(r'"([^"]+)"', re.search(r"FUR_SONG_NAMES \{(.*?)\}", fur)[1])
    assert ids[0] == "menuloop" and len(ids) == len(titles)
    want = list(dict.fromkeys([L["song"] for L in levels if L["song"]] + [n for n in ids if n in music.MODULES]))
    with ProcessPoolExecutor(5) as ex:
        songs = dict(zip(want, ex.map(music.song, want)))
    for n in [n for n, v in songs.items() if v is None]:
        print("no music for " + n)
        del songs[n]
    img = player_images()
    # the player's pictures and each song: a bank from its start on
    fixed = {}
    for key, d in [("player", img)] + [("song " + n, v["notes"]) for n, v in songs.items()]:
        fixed[key] = len(pool.banks)
        for k in range(0, len(d), BANK):
            pool.banks.append(bytearray(d[k:k + BANK] + bytes(len(d[k:k + BANK]) & 1)))      # (even addresses only: the console's fast copy)
    start = pool.add(sky_tiles() + b"".join(FIXED))
    sky = pool.add(sky_maps())
    for L in levels:
        pool.add(L["cells"])
        for c in L["vmap"] + L["map"]:
            pool.add(c)
        for _, _, _, d in L["rec"]:
            if d:
                pool.add(d)
    ends = pool.add(end_particles())
    for v in songs.values():
        for y, _, _ in v["samples"]:
            pool.add(y)
    pool.place()
    out = []
    for L in levels:
        rec = b"".join(struct.pack("<BBHHH", kind, k, 0x4000 + s * 32, *((0, 0) if d is None else pool.at[d][::-1]))
                       + struct.pack("<H", len(d or b"")) for kind, k, s, d in L["rec"])
        assert len(rec) <= BANK
        rb, ra = pool.put(len(rec))
        pool.banks[rb][ra:ra + len(rec)] = rec
        size = len(level_data(L, pool, 0)[0])
        assert size <= BANK, (L["name"], size)
        b, a = pool.put(size)
        d, at = level_data(L, pool, a)
        pool.banks[b][a:a + size] = d
        song = list(songs).index(L["song"]) if L["song"] in songs else 255
        cb, ca = pool.at[L["cells"]]
        out.append("    { %s },  // %s" % (", ".join(str(v) for v in (
            b, rb, cb, L["top"], L["n_logic"], song, L["flags"], L["saws"], L["n_swap"], L["w"], L["end_x"], len(L["rec_n"]), ra, ca,
            at["recn"], at["logic"], at["beats"], at["coltab"], at["swaps"], at["vcol"], at["mcol"], at["obj"], at["deco"], at["pal"])), L["name"]))
        print("%s: %d KB in its bank, records %d KB, cells %d KB" % (L["name"], size >> 10, len(rec) >> 10, len(L["cells"]) >> 10))
    sb, sa = pool.at[start]
    t = "// Generated by ws/tools/convert.py - do not edit\n#include \"ws_level.h\"\n"
    t += "const WsLevel __far ws_levels[] = {\n%s\n};\nconst uint8_t ws_level_count = %d;\n" % ("\n".join(out), len(levels))
    t += "const uint8_t ws_player_bank = %d, ws_start_bank = %d;\nconst uint16_t ws_start_addr = %d, ws_start_len = %d;\n" % (fixed["player"], sb, sa, len(start))
    t += "const uint8_t ws_sky_bank = %d;\nconst uint16_t ws_sky_addr = %d;\n" % pool.at[sky]
    assert "#define SKY_N %du " % SKY_TILES in (ROOT / "ws/include/ws_level.h").read_text(), SKY_TILES
    t += "const uint8_t ws_end_bank = %d;\nconst uint16_t ws_end_addr = %d;\n" % pool.at[ends]
    t += "const uint16_t __far ws_spr_pal[16] = { %s };\n" % ", ".join("0x%03X" % v for v in sprite_palette())
    t += "const uint16_t __far ws_obj_pal[48] = { %s };\n" % ", ".join("0x%03X" % v for v in shades.colours())
    smp, sng = [], []
    for n, v in songs.items():
        sng.append("    { %d, 0, %d, %d },  // %s\n" % (fixed["song " + n], v["loop"], len(smp), n))
        for y, end, loop in v["samples"]:
            k, a = pool.at[y]
            smp.append("    { %d, %d, %d, %d, 0 },\n" % (a, a + end, loop, k))
        print(v["text"])
    t += "const WsSong __far ws_songs[] = {\n%s};\nconst WsSample __far ws_samples[] = {\n%s};\n" % ("".join(sng) or "{ 0 }", "".join(smp) or "{ 0 }")
    rooms = [k for k, n in enumerate(ids) if n in songs]
    t += "const uint8_t __far ws_fur_song[] = { %s };\n" % ", ".join(str(list(songs).index(n)) if n in songs else "255" for n in ids)
    t += "".join('static const char __far name_%d[] = "%s";\n' % (k, titles[k]) for k in rooms)
    t += "const char __far * const __far fur_names[] = { %s };\n" % ", ".join("name_%d" % k for k in rooms)
    t += "const uint8_t __far ws_music_id[] = { %s };\nconst uint8_t __far ws_music_n = %d;\n" % (", ".join(map(str, rooms)), len(rooms))
    t += looks.make(pool)
    (OUT / "levels.c").write_text(t, newline="\n")
    assert all(len(b) <= BANK for b in pool.banks)
    (OUT / "data.bin").write_bytes(b"".join(bytes(b).ljust(BANK, b"\xff") for b in pool.banks))
    print("%d levels: %d banks, %.1f MB" % (len(levels), len(pool.banks), len(pool.banks) / 16))


if __name__ == "__main__":
    main()
