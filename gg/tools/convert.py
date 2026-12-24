#!/usr/bin/env python3
"""Game Gear level converter: everything a level shows, worked out at build time (gg/README.md).

The camera moves at one speed and only forward, so per level this bakes, in the VDP's own formats:
  tiles     4bpp tiles (background, sprite pairs), their VRAM place planned over the whole level
  uploads   by camera column: which tiles go where (background, sprites, animated tiles)
  metatiles sets of 256 (4 name table words each, planar) + a map of its own (not the collision map)
  sprites   each object: its sprites with final tile numbers, per animation state
  colours   colour RAM by camera x: every trigger and fade
  logic     the objects the player can touch
  beats     the song's hits by frame
All levels share one pool of data (class Pool): what is the same is stored once. Output: gg/gen/data.bin, the ROM
from bank 2 on (build.py puts it behind the code), and gg/gen/lv_index.c, where everything is.
Usage: python gg/tools/convert.py [level ...]      (default: every level of the game; run songs.py first)
"""
import json
import re
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gg" / "tools"), str(ROOT / "tools")]
import bg_stream as BS
import build_bg_tiles as BG
import gg_convert as GC
import gg_sprites as GS

OUT = ROOT / "gg" / "gen"
DATA_BANK = 16           # (gg/tools/build.py)
SPEED = 714
VIEW_AHEAD = 10          # columns loaded past the camera's (gameplay.c VIEW_MT_W)
LIVE = 13                # columns a background tile keeps its place, from its loading
PLAYER_TILES = 4
COL_BREAKABLE = 0x16     # include/collision.h
FIXED_PAIRS = 34         # kept free for what every level shows: %, ATTEMPT, death effect
NT_TILES = 448
SKY_AT = NT_TILES - 24   # the sky's pattern: a place of its own, gg/src/play.c moves it (parallax)
ROWS = 64
STATES_DECO, STATES_ANIM, COIN_FRAMES = 6, 4, 6

ART = BS.Art()
SRC = GS.Sources()
GBVRAM = GS.gb_vram()


def tile_bytes(px):
    return GC.gg_tile_bytes(px)


def hflip(px):
    return tuple(px[y * 8 + 7 - x] for y in range(8) for x in range(8))


def vflip(px):
    return tuple(px[(7 - y) * 8 + x] for y in range(8) for x in range(8))


def gg_colour(c):
    """CGB word -> CRAM word (4 bits a channel)"""
    r, g, b = [((c >> s & 31) * 15 + 15) // 31 for s in (0, 5, 10)]
    return r | g << 4 | b << 8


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


def colour_track(level, objs, lay, end_x):
    """[(camera x, 16 words of palette 0, the background's words of palette 1)]"""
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
    extra = [s for s in lay.pal1[len(GC.SPR_BASE) - len(lay.merged):]]
    spr = sprite_colours()

    def words():
        d = derived(cur)
        d.update(spr)
        p0 = [gg_colour(d[s] & 0x7FFF) if d[s] != 0x8000 else 0 for s in lay.pal0]
        p0 += [0] * (16 - len(p0))
        p1 = [0 if d[s] == 0x8000 else gg_colour(d[s] & 0x7FFF) for s in lay.pal1]
        return p0, p1 + [0] * (16 - len(p1))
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
    return out, extra


def sprite_colours():
    t = (ROOT / "src" / "graphics" / "gbc_palettes.c").read_text()
    t = re.sub(r"//[^\n]*", "", t[t.index("gbc_sprite_palettes[32]"):])
    c = [tuple(map(int, m)) for m in re.findall(r"RGB8\((\d+), (\d+), (\d+)\)", t)][:32]
    out = {}
    for p, names in GC.SPR_SRC.items():
        for v, n in enumerate(names):
            if n:
                out.setdefault(n, word([x >> 3 for x in c[p * 4 + v]]))
    return out


# ---------------------------------------------------------------- background
def sky_cell(row, col):
    """the pattern's tile (of 24) at a tile row, column: its lower half is the upper one 32 pixels further"""
    return (row % 3) * 8 + ((col + 4) & 7 if row >= 3 else col)


def sky_banks():
    """The sky's pattern in its 64 places as what changes: 2 banks. The first: from 0x8000 on, by step d (256 bytes
    each, d = 0: all tiles) and new place p: tiles to send, bank (0, 1), address of their list; a list is VRAM command,
    address of the 32 bytes for each tile"""
    b = []
    for k in range(4):
        b += GC.c_bytes((ROOT / "src" / "graphics" / ("bg_parallax_data_%d.c" % k)).read_text(), "bg_parallax_phases_%d" % k)
    idx = [GC.CORE.index(s) for s in GC.SRC[3]]                # (the same in every level: Background checks it)
    P = [[tile_bytes(tuple(idx[v] for v in px)) for px in GC.gb_tiles(b[p * 768:p * 768 + 768])] for p in range(64)]
    for q in P:
        assert all(q[r * 8 + c] == q[sky_cell(r, c)] for r in range(6) for c in range(8))
    kinds = list(dict.fromkeys(t for q in P for t in q))
    banks = [bytearray(1280), bytearray()]
    at = []
    for bk in banks:
        at.append({t: 0x8000 + len(bk) + 32 * i for i, t in enumerate(kinds)})
        bk += b"".join(kinds)
    for d in range(5):
        k = 0 if d in (1, 2) else 1
        for p in range(64):
            L = [t for t in range(24) if d == 0 or P[p][t] != P[(p - d) & 63][t]]
            struct.pack_into("<BBH", banks[0], d * 256 + p * 4, len(L), k, 0x8000 + len(banks[k]))
            for t in L:
                banks[k] += struct.pack("<HH", (SKY_AT + t) * 32 | 0x4000, at[k][P[p][t]])
    assert all(len(x) <= 16384 for x in banks), [len(x) for x in banks]
    return [bytes(x).ljust(16384, b"\xff") for x in banks]


GND_TOP, GND_BOT = [0, 1, 1, 1, 1, 1, 1, 2], [3, 4, 4, 4, 4, 4, 4, 5]
GND_LOOK = {2: 0, 6: 0, 1: 1, 5: 1, 136: 2, 137: 2}


class Background:
    def __init__(self, name, cols, novel):
        self.lay = lay = GC.Layout(name, GC.used_colours(ART, name, cols, novel))
        art = ROOT / "levels" / "chr_data" / "game_art"
        ground = [lay.bake(p, 4) for p in GC.gb_tiles((art / "menu_ground_tiles.bin").read_bytes())]
        assert lay.group[3] == 0 and lay.idx[3] == [GC.CORE.index(s) for s in GC.SRC[3]]
        saws = GC.gb_tiles((art / "saw_anim_tiles.bin").read_bytes())[:3 * BG.SAW_TILES]
        big = any(m in BG.BIG_SAW_PARTS and m not in novel for c in cols for m in c)
        base = {}

        def saw_tile(t):
            return tuple(lay.bake(saws[f * BG.SAW_TILES + t], 2 if t >= 48 else 0) for f in range(3))

        def look(m, c):
            """per quarter: (frames of baked pixels) or None (the backdrop), palette group"""
            if m in novel:
                d = novel[m]
                qs = d["cgb_at"][GC.at_index(d["cgb_at"], c)][1] if d.get("cgb_at") else d["cgb"]
                pal = d["pal_at"][GC.at_index(d["pal_at"], c)][1] if d.get("pal_at") else d["pal"]
                ps = GC.quarter_pals(pal)
                out = []
                for q, p in zip(qs, ps):
                    if not q:
                        out.append(None)
                    elif GC.is_spin(q):
                        out.append((tuple(lay.bake(f, p) for f in q), lay.group[p]))
                    else:
                        out.append(((lay.bake(q, p),), lay.group[p]))
                return out
            if m not in base:
                ps = GC.quarter_pals(GC.FD_PAL[m])
                out = [None if q is None else ((lay.bake(q, ps[i]),), lay.group[ps[i]])
                       for i, q in enumerate(BS.quarters(ART, name, m, 1, big))]
                st = BG.SAW_METATILES.get(m)
                if st and (m != BG.SAW_CENTER_MT or big):
                    out = [(saw_tile(t), 0) if t is not None else None for t in st]
                base[m] = out
            return base[m]

        def cell(m, c, r):
            tx = (c & 3) * 2
            if m in GND_LOOK and m not in novel:
                k = GND_LOOK[m]
                a, b = GND_TOP[tx:tx + 2], GND_BOT[tx:tx + 2]
                ids = (b + b, b + a, a + b)[k]
                return [((ground[t],), 0, 2 if k == 1 else 0) for t in ids]
            ty = ((r + 1) % 3) * 2
            return [(q[0], q[1], 0) if q else (("sky", sky_cell(ty + (i >> 1), tx + (i & 1))), 0, 0)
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
    """VRAM tiles: background places, sprite places (pairs below tile 256); by column intervals"""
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


def fixed_pairs(lay):
    """the pairs every level keeps loaded behind the player's tiles (gg/include/hud.h FIX_*): 0-9 % A T E M P
    (Pusab, the picture in the upper half), the 8 of the death effect"""
    font = GC.c_bytes((ROOT / "src" / "graphics" / "Font.c").read_text(), "FontPusab")
    out = []
    for g in [3 + k for k in range(10)] + [1] + [13 + ord(c) - 65 for c in "ATEMP"]:
        px = GC.gb_tiles(font[g * 16:g * 16 + 16])[0]
        out.append(tile_bytes([lay.spr_index(7, v) for v in px]) + bytes(32))
    for k in range(8):
        px = [lay.spr_index(0, v) for r in GS.pair_pixels(GBVRAM, (0, SRC.death[0] + 2 * k, 0, 0, 0)) for v in r]
        out.append(tile_bytes(px[:64]) + tile_bytes(px[64:]))
    d = GC.gb_tiles(GC.c_bytes((ROOT / "src/graphics/pause_button_tiles.c").read_text(encoding="utf8"), "checkpoint_diamond_tiles[64] ="))
    out += [b"".join(tile_bytes([lay.spr_index(1, v) for v in t]) for t in d[k:k + 2]) for k in (0, 2)]     # practice mode
    # ATTEMPT 48 pixels wide (hud.h FIX_WORD): the T a pixel narrower, neighbours share an outline
    word, x0 = [0] * (48 * 8), 0
    for c, step in zip("ATTEMPT", (7, 6, 6, 8, 7, 7, 7)):
        g = 13 + ord(c) - 65
        px = GC.gb_tiles(font[g * 16:g * 16 + 16])[0]
        for y in range(8):
            row = list(px[y * 8:y * 8 + 8])
            if c == "T":
                del row[3]
            for x, v in enumerate(row):
                word[y * 48 + x0 + x] = word[y * 48 + x0 + x] or v
        x0 += step
    out += [tile_bytes([lay.spr_index(7, word[y * 48 + x + k]) for y in range(8) for k in range(8)]) + bytes(32) for x in range(0, 48, 8)]
    assert len(out) <= FIXED_PAIRS - 2
    return out


def convert(name, ident_no):
    data = ROOT / "levels" / "level_data"
    raw = (data / (name + ".bin")).read_bytes()
    cols = [list(raw[i:i + ROWS]) for i in range(0, len(raw), ROWS)]
    novel = {int(k): v for k, v in json.loads((data / (name + "_novel.json")).read_text()).items()}
    objs = GS.level_object_list(name)
    bg = Background(name, cols, novel)
    lay = bg.lay
    w = len(cols)
    end_x = (w - VIEW_AHEAD) * 16
    top = next(r for r in range(ROWS) if any(col[r] for col in cols))
    top = min(top, 50)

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

    # levels with mirror portals: each pair again flipped, right behind it (sprites have no flip bit)
    mirrors = any(o == O["OBJ_MIRROR_PORTAL"] for _, _, o in objs)
    pair_data, pair_no = [], {}

    def pair_of(keys):
        """the pair number of a sprite, or of several one on the other (the first on top): the GB needs them for
        their colours, a GG sprite has them all"""
        px = [0] * 128
        for key in reversed(keys):
            k = [v and lay.spr_index(key[2], v) for r in GS.pair_pixels(GBVRAM, key) for v in r]
            px = [a or b for a, b in zip(k, px)]
        d = tile_bytes(px[:64]) + tile_bytes(px[64:])
        if d not in pair_no:
            pair_no[d] = len(pair_data)
            m = [v for y in range(16) for v in px[y * 8:y * 8 + 8][::-1]]
            pair_data.append(d + (tile_bytes(m[:64]) + tile_bytes(m[64:]) if mirrors else b""))
        return pair_no[d]
    def merged(s):
        """[(dx, dy, key)] -> [(dx, dy, pair)], what is at the same place as one, nothing for empty ones"""
        at = {}
        for dx, dy, k in s:
            at.setdefault((dx, dy), []).append(k)
        out = [(dx, dy, pair_of(k)) for (dx, dy), k in at.items()]
        return [v for v in out if any(pair_data[v[2]])]
    shown, ids = [], []
    for x, y, o in sorted(objs, key=lambda t: t[0]):
        if o >= 128 or o == O["OBJ_LEVEL_END"]:
            continue
        v = views(o)
        if v:
            shown.append((x, y, v[0], [merged(s) for s in v[1]]))
            ids.append(o)
    # camera columns a pair is needed in: visible from cam = x - 128 - 16 to x + 80; loaded 2 columns ahead
    pair_use = {}
    for x, y, kind, st in shown:
        for s in st:
            for _, _, p in s:
                pair_use.setdefault(p, set()).add(x)
    pair_iv = {}
    for p, xs in pair_use.items():
        iv = []
        for x in sorted(xs):
            a, b = (x - 144) // 16 - 2, (x + 80) // 16 + 1
            if iv and a <= iv[-1][1] + 2:
                iv[-1][1] = max(iv[-1][1], b)
            else:
                iv.append([a, b])
        pair_iv[p] = iv
    # the end wall's glow and particles (gg/src/end.c): each tile pair in its 4 flips, there for the last stretch
    end_col = (w - 10) * 16 - 104 >> 4
    end_p = [pair_of([(0, 36 + 2 * k, 7, f & 1, f >> 1)]) for k in range(14) for f in range(4)]
    for i, p in enumerate(dict.fromkeys(end_p)):
        pair_iv.setdefault(p, []).append([end_col - 12 + i // 4, w])

    # ------------ background tiles
    tile_no, tiles = {}, []           # frames -> number

    def tile_of(frames, fl):
        """(number, flips) of a tile: one of its flipped versions may be there already"""
        if frames in tile_no:
            return tile_no[frames], fl
        if frames[0] == "sky":
            tile_no[frames] = len(tiles)
            tiles.append(frames)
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
            q4 = []
            for frames, g, fl in col[r]:
                t, f = tile_of(frames, fl)
                q4.append((t, g, f))
                use.setdefault(t, set()).add(c)
            out.append(tuple(q4))
        cellt.append(out)
    swapt = []
    for c, r, kind, q in bg.swaps:
        q4 = [(*tile_of(frames, fl), g) for frames, g, fl in q]
        for t, _, _ in q4:
            use.setdefault(t, set()).add(c)
        swapt.append((c, r, kind, q4))
    # places: a column's tiles load while the camera is VIEW_AHEAD + 1 columns before it
    tile_iv = {t: intervals(u, 0, LIVE - 1, 2) for t, u in use.items()}
    first_spr = PLAYER_TILES + 2 * FIXED_PAIRS
    spr_jobs = sorted((max(a, 0), b, p) for p, iv in pair_iv.items() for a, b in iv)
    spr = Space(first_spr, 256, range(first_spr, 256, 2))
    place_p = {}
    for a, b, p in spr_jobs:
        s = spr.take(a, b, 2)
        if s is None:
            raise SystemExit("%s: no room for sprites at column %d" % (name, a))
        place_p.setdefault(p, []).append((a, b, s))
    spr_top = max([first_spr - 2] + [s for v in place_p.values() for _, _, s in v]) + 2
    fixed = {t: SKY_AT + f[1] for f, t in tile_no.items() if f[0] == "sky"}
    end = SKY_AT
    bgs = Space(spr_top, end, list(range(256, end)) + list(range(255, spr_top - 1, -1)))
    place_t = {}
    for a, b, t in sorted((max(a, 0), b, t) for t, iv in tile_iv.items() if t not in fixed for a, b in iv):
        s = bgs.take(a, b)
        if s is None:
            raise SystemExit("%s: no room for background tiles at column %d" % (name, a))
        place_t.setdefault(t, []).append((a, b, s))

    def at(places, c):
        return next(s for a, b, s in places if a <= c <= b)

    # ------------ tile data and uploads
    ups, gone = {}, {}
    anim_free, anim_peak = {k: -1 for k in range(160)}, 0
    place_t.update({t: [(-99, 1 << 30, s)] for t, s in fixed.items()})
    for t, pl in place_t.items():
        fr = tiles[t]
        if t in fixed:
            continue
        for a, b, s in pl:
            col = max(a - VIEW_AHEAD, 0)
            if len(fr) == 1:
                ups.setdefault(col, []).append((1, s, tile_bytes(fr[0])))
            else:
                ups.setdefault(col, []).append((3, s, b"".join(tile_bytes(f) for f in fr), b))
    for p, pl in place_p.items():
        for a, b, s in pl:
            ups.setdefault(a, []).append((2, s, pair_data[p]))
            if mirrors:
                gone.setdefault(b + 1, []).append(s >> 1)
    ups.setdefault(0, []).extend((4, PLAYER_TILES + 2 * i, d) for i, d in enumerate(fixed_pairs(lay)))
    # animated tiles: a table entry each while they are shown
    offs = {}
    for col in sorted(ups):
        for i, u in enumerate(ups[col]):
            if u[0] == 3:
                k = next(k for k in anim_free if anim_free[k] < col)
                end = u[3] - VIEW_AHEAD + 1          # (the column just left the screen)
                anim_free[k] = end
                anim_peak = max(anim_peak, k + 1)
                offs.setdefault(max(end, col + 1), []).append(k)
                ups[col][i] = (3, u[1], u[2], k)
    # record, 8 bytes: VRAM command, bank, address, blocks of 32 bytes, kind, number. Kinds: 0 load; 1 load, animated
    # from now on (table entry number); 2 no longer animated; 3 load a sprite pair (levels with mirror portals: its
    # flipped version is behind it; number: its place / 2), 4 the pair is no longer shown
    rec, rec_n = [], []                     # (command, data, blocks, kind, number)
    lastc = max(list(ups) + list(offs))
    peak_up = 0
    for col in range(lastc + 1):
        rec += [(0, None, 0, 2, k) for k in offs.get(col, [])]
        rec += [(0, None, 0, 4, k) for k in sorted(gone.get(col, []))]
        L = ups.get(col, [])
        if col:
            peak_up = max(peak_up, sum(2 if u[0] == 2 else 1 for u in L))
        for u in L:
            kind = {1: 0, 2: 3 if mirrors else 0, 3: 1, 4: 0}[u[0]]
            rec.append((u[1] * 32 | 0x4000, u[2], 2 if u[0] in (2, 4) else 1, kind, u[3] if kind == 1 else u[1] >> 1 if kind == 3 else 0))
        rec_n.append(len(rec))

    # ------------ metatiles: sets of 256, planar
    sets, col_set, vmap = [{}], [], []
    for c, col in enumerate(cellt):
        ms = []
        for q4 in col:
            words = []
            for t, g, f in q4:
                s = at(place_t[t], c)
                words.append(s | (f & 1) << 9 | (f >> 1) << 10 | g << 11)
            ms.append(tuple(words))
        new = {m for m in ms if m not in sets[-1]}
        if len(sets[-1]) + len(new) > 256:
            sets.append({})
        for m in ms:
            sets[-1].setdefault(m, len(sets[-1]))
        col_set.append(len(sets) - 1)
        b = bytes(sets[-1][m] for m in ms)
        vmap.append(b)
    # cells with two looks, 20 bytes: column, row, kind, the 4 name table words of each look
    swaps = b""
    for c, r, kind, q4 in swapt:
        a = [at(place_t[t], c) | (f & 1) << 9 | (f >> 1) << 10 | g << 11 for t, g, f in cellt[c][r - top]]
        b = [at(place_t[t], c) | (f & 1) << 9 | (f >> 1) << 10 | g << 11 for t, f, g in q4]
        swaps += struct.pack("<HBB8H", c, r, kind, *a, *b)
    n_swap = len(swapt)
    swaps += struct.pack("<HBB8H", 0x7000, 0, 0, *[0] * 8)
    set_data = []
    for s in sets:
        L = sorted(s, key=s.get)
        L += [(0, 0, 0, 0)] * (256 - len(L))
        set_data.append(b"".join(bytes(m[q] & 255 for m in L) + bytes(m[q] >> 8 for m in L) for q in range(4)))

    # ------------ object draw lists: one bank
    defs, def_at, items_at = bytearray(), {}, {}

    def items(lst):
        # (draw_objects, gg/src/play.c: the ones well inside the screen are not clipped)
        assert all(-16 <= dx <= 40 and -16 <= dy <= 40 for dx, dy, _ in lst), lst
        b = bytes([len(lst)]) + b"".join(struct.pack("<bbB", dy, dx, t) for dx, dy, t in lst)
        if b not in items_at:
            items_at[b] = len(defs)
            defs.extend(b)
        return items_at[b]
    inst = [[], []]             # what the player uses first (8 sprites a line: the last ones are lost), then decorations
    for (x, y, kind, st), o in zip(shown, ids):
        cx = max((x - 144) // 16, 0)
        ptrs = []
        for s in st:
            ptrs.append(items([(dx, dy, at(place_p[p], cx)) for dx, dy, p in s]))
        key = (kind, tuple(ptrs))
        if key not in def_at:
            if len(set(ptrs)) == 1:
                def_at[key] = (0, None, ptrs[0])
            else:
                def_at[key] = (kind, ptrs, None)
        inst[SRC.deco_of.get(o) is not None].append((x, y, key))
    head = 8 * (len(inst[0]) + len(inst[1]) + 2)
    base = head                 # (from the start of these data; reloc: the words main() adds its address to)
    reloc = []
    tabs = {}
    for key, (kind, ptrs, one) in def_at.items():
        tabs[key] = len(defs)
        reloc += [head + len(defs) + 2 * i for i in range(len(ptrs or [one]))]
        defs.extend(b"".join(struct.pack("<H", base + p) for p in (ptrs or [one])))
    ob = bytearray()
    for part in inst:
        for x, y, key in part:
            reloc.append(len(ob) + 4)
            ob += struct.pack("<HHHBB", x, y, base + tabs[key], def_at[key][0], 0)
        ob += struct.pack("<HHHBB", 0x7000, 0, 0, 0, 0)
    ob += defs
    assert len(ob) <= 16384, len(ob)

    # ------------ the rest
    logic = b"".join(struct.pack("<HHBB", x, y, o, 0) for x, y, o in sorted(objs, key=lambda t: t[0])
                     if o < 38 and o != O["OBJ_LEVEL_END"] or o in (O["OBJ_MIRROR_PORTAL"], O["OBJ_MIRROR_EXIT"]))
    n_logic = len(logic) // 6
    logic += b"\xff" * 6
    track, extra = colour_track(name, objs, lay, end_x)
    pal = [(x, struct.pack("<32H", *p0, *p1)) for x, p0, p1 in track]
    song = level_song(name)
    beats = beat_list(song, song_hz(song)) if song else b"\xff\xff\0"
    coltab = bytearray(collision_table(novel))
    print("%s: %d columns, top row %d; background: %d tiles (%d animated, at most %d at once), %d tile sets; "
          "sprites: %d pairs, tiles up to %d; %d objects, %d touchable; most tiles a column: %d; "
          "colour steps %d%s"
          % (name, w, top, len(tiles), sum(len(t) > 1 and t[0] != "sky" for t in tiles), anim_peak, len(sets), len(pair_data), spr_top,
             len(shown), n_logic, peak_up, len(track), "; mirrored sections" if mirrors else ""))
    mtop = min(top, 48)
    lc = (ROOT / "src" / "level_collision.c").read_text()
    saws = int(re.search(r"\{ level_col_%s, \w+, \d+, \d+, (\d)," % name, lc).group(1))     # (bg_level_info)
    pals = lay.pal0 + [None] * (16 - len(lay.pal0)) + lay.pal1
    assert pals.index("A") == 5
    acc = [pals.index("A", 6) if "A" in pals[6:] else 0, pals.index("A2") if "A2" in pals else 0]
    assert pals.count("A2") < 2
    return dict(acc=acc, endt=bytes(at(place_p[p], w - 1) for p in end_p), n_swap=n_swap, swaps=swaps, flags=flags, saws=saws, deco_ofs=8 * (len(inst[0]) + 1), shown=[(x, y, o, st) for (x, y, _, st), o in zip(shown, ids)], name=name, w=w, top=top, song=song, sky=lay.pal0.index("S"), n_logic=n_logic, rec=rec, rec_n=rec_n,
                sets=set_data, col_set=col_set, vmap=vmap, map=[bytes(c[mtop:]) for c in cols], mtop=mtop,
                obj=bytes(ob), reloc=reloc, pal=pal, logic=logic, beats=beats, coltab=bytes(coltab))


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
                    out.append((round(now * 59.92 / hz), c))
            return b"".join(struct.pack("<HB", a, c) for a, c in out) + b"\xff\xff\0"
    raise SystemExit("no beats for " + name)


def song_hz(name):
    import gg_songs as S
    for f in (ROOT / "music" / "Furnace").glob("*.fur"):
        if S.song_ident(f.stem) == name:
            return next(s["hz"] for n, s in S.gba.songs(f.stem) if n == f.stem)


def player_images():
    """the player's images as GG tiles by id (gg/src/play.c PL_*), then all again upside down"""
    text = (ROOT / "src" / "sprites" / "cube_icon_frames.c")
    if not text.exists():
        text = next((ROOT / "src").rglob("cube_icon_frames.c"))
    fr = GC.c_bytes(text.read_text(), "cube_icon_frames")
    mc = GC.c_bytes(next((ROOT / "src").rglob("mini_cube_frames.c")).read_text(), "mini_cube_frames")
    blank = tuple([0] * 64)

    def image(k, src=fr, n=4):
        return GC.gb_tiles(src[k * 64:k * 64 + 16 * n])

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
        t = GC.gb_tiles(mc[(32 * 12 + k) * n_mc:(32 * 12 + k) * n_mc + 16])[0]
        im[216 + k], im[228 + k] = mini(t), mini(hflip(vflip(t)))
    for s in range(12):         # the mini ship's, 30 degrees a step (mini_spin_img)
        k = (2, 0, 16, 17, 18, 4)[s % 6]
        t = image(84 + k if k < 16 else 105 + k - 16)[0]
        im[176 + s] = mini(hflip(vflip(t)) if (s % 6 == 5) != (s >= 6) else t)
    out = bytearray()
    for g in range(4):          # upright, upside down, both again for the mirrored view
        for i in range(256):
            m = im.get(i, [blank] * 4)
            tilted = 64 <= i < 128 or 176 <= i < 188 or 192 <= i < 197 or 200 <= i < 205 or 213 <= i < 216 or 240 <= i < 243
            if g & 1 and tilted:
                m = flip_y(m)
            if g & 2:
                m = [hflip(x) for x in m]
            out += b"".join(tile_bytes(x) for x in m)
    return bytes(out)


class Pool:
    """ROM banks filled with pieces of up to 16 KB; the same bytes are stored once"""
    def __init__(self, first):
        self.first, self.want, self.at = first, {}, {}

    def add(self, d):
        self.want[d] = len(d)
        return d

    def place(self):
        banks, start, last = [], 0, None
        for d in sorted(self.want, key=len, reverse=True):
            if len(d) != last:
                start, last = 0, len(d)
            while start < len(banks) and len(banks[start]) + len(d) > 16384:
                start += 1
            if start == len(banks):
                banks.append(bytearray())
            self.at[d] = (self.first + start, 0x8000 + len(banks[start]))
            banks[start] += d
        return [bytes(b).ljust(16384, b"\xff") for b in banks]


def one_level(n):
    import contextlib
    import io
    s = io.StringIO()
    with contextlib.redirect_stdout(s):
        r = convert(n, 0)
    return r, s.getvalue()


def main():
    text = (ROOT / "src" / "assets.c").read_text()
    order = re.findall(r"&level_(\w+)", text.split("game_levels[] = {")[1].split("};")[0])
    names = sys.argv[1:] or [n for n in order if not re.fullmatch(r"test\d*", n)]
    OUT.mkdir(parents=True, exist_ok=True)
    rom = []                                # banks from DATA_BANK on
    with ProcessPoolExecutor(5) as ex:
        levels = []
        for r, s in ex.map(one_level, names):
            print(s, end="")
            levels.append(r)
    # the player's images, the metatile sets (8 a bank), the songs
    d = player_images()
    b_player = DATA_BANK + len(rom)
    rom += [d[k:k + 16384] for k in range(0, len(d), 16384)]
    b_end = DATA_BANK + len(rom)
    v = re.search(r"end_particle_steps\[[^=]*=\s*\{(.*)\};", (ROOT / "src" / "graphics" / "end_particles.c").read_text(), re.S)[1]
    v = [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", re.sub(r"//[^\n]*|/\*.*?\*/", "", v))]
    assert len(v) == 128 * 16 * 4
    # y, x, tile pair * 4 + flips
    rom += [b"".join(bytes((v[i], v[i + 1], (v[i + 2] - 36) * 2 + (v[i + 3] >> 5 & 3))) for i in range(0, len(v), 4)).ljust(16384, b"\xff")]
    b_sky = DATA_BANK + len(rom)
    rom += sky_banks()
    b_sets, sets = DATA_BANK + len(rom), {}
    for r in levels:
        r["set_no"] = [sets.setdefault(s, len(sets)) for s in r["sets"]]
    assert len(sets) <= 256, len(sets)
    d = b"".join(sets)
    rom += [d[k:k + 16384].ljust(16384, b"\xff") for k in range(0, len(d), 16384)]
    b_songs = DATA_BANK + len(rom)
    d = (OUT / "mu_songs.bin").read_bytes()
    songs = json.loads((OUT / "mu_songs.json").read_text())
    rom += [d[k:k + 16384].ljust(16384, b"\xff") for k in range(0, len(d), 16384)]
    # pieces without addresses in them first, then the tables with their places
    pool = Pool(0)
    for r in levels:
        for _, data, *_ in r["rec"]:
            if data:
                pool.add(data)
        for d in r["vmap"] + r["map"] + [p for _, p in r["pal"]]:
            pool.add(d)
        r["misc"], r["off"] = bytearray(), {}
        for tag, d in (("recn", struct.pack("<%dH" % len(r["rec_n"]), *r["rec_n"])), ("logic", r["logic"]),
                       ("beats", r["beats"]), ("coltab", r["coltab"]), ("swaps", r["swaps"]), ("endt", r["endt"])):
            r["off"][tag] = len(r["misc"])
            r["misc"] += d
        assert len(r["misc"]) <= 16384, r["name"]
        r["misc"] = pool.add(bytes(r["misc"]))
        r["obj_pad"] = pool.add(b"OBJ" + r["name"].encode().ljust(32) + bytes(max(len(r["obj"]) - 35, 0)))
        r["idx_len"] = 8 * r["w"] + 5 * (len(r["pal"]) + 1)
        r["idx_pad"] = pool.add(b"IDX" + r["name"].encode().ljust(32) + bytes(r["idx_len"] - 35))
    prac = pool.add(beat_list("stayinsideme", song_hz("stayinsideme")))         # (practice mode's song)
    pool.first = DATA_BANK + len(rom)
    pb = [bytearray(b) for b in pool.place()]

    def put(pad, d):
        b, a = pool.at[pad]
        assert len(d) <= len(pad)
        pb[b - pool.first][a - 0x8000:a - 0x8000 + len(pad)] = d.ljust(len(pad), b"\xff")
        return b, a
    recs = bytearray()
    b_rec = pool.first + len(pb)
    rows = []
    for r in levels:
        idx = bytearray()
        for k, v in enumerate(r["vmap"]):       # by column: address (of map row 0), bank, set
            b, a = pool.at[v]
            idx += struct.pack("<HBB", a - r["top"], b, r["set_no"][r["col_set"][k]])
        for v in r["map"]:                      # by column: address (of map row 0), bank
            b, a = pool.at[v]
            idx += struct.pack("<HBB", a - r["mtop"], b, 0)
        for x, p in r["pal"]:                   # colour steps: camera x, address, bank
            b, a = pool.at[p]
            idx += struct.pack("<HHB", x, a, b)
        idx += struct.pack("<HHB", 0xFFFF, 0, 0)
        bi, ai = put(r["idx_pad"], bytes(idx))
        bo, ao = pool.at[r["obj_pad"]]
        ob = bytearray(r["obj"])
        for k in r["reloc"]:
            struct.pack_into("<H", ob, k, struct.unpack_from("<H", ob, k)[0] + ao)
        put(r["obj_pad"], bytes(ob))
        rb, ra = b_rec + len(recs) // 16384, 0x8000 + len(recs) % 16384
        for cmd, data, n, kind, k in r["rec"]:
            b, a = pool.at[data] if data else (0, 0)
            recs += struct.pack("<HBHBBB", cmd, b, a, n, kind, k)
        bm, am = pool.at[r["misc"]]
        rows.append("    { %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %s }," % (
            bo, rb, bm, bi, r["top"], r["n_logic"], list(songs).index(r["song"]) if r["song"] else 255, r["sky"], r["flags"], r["saws"], r["n_swap"], *r["acc"], r["w"],
            len(r["rec_n"]), ", ".join("0x%04X" % v for v in (
                ao, ao + r["deco_ofs"], ra, *(am + r["off"][t] for t in ("recn", "logic", "beats", "coltab", "swaps", "endt")),
                ai, ai + 4 * r["w"], ai + 8 * r["w"]))))
    rom += [bytes(b) for b in pb]
    rom += [bytes(recs[k:k + 16384]).ljust(16384, b"\xff") for k in range(0, len(recs), 16384)]
    assert len(rom) + DATA_BANK <= 256, "more than 4 MB"
    (OUT / "data.bin").write_bytes(b"".join(rom))
    H = ["/* Generated by gg/tools/convert.py - do not edit */", "#include \"gglevel.h\"", "",
         "const uint8_t gg_player_bank = %d, gg_sets_bank = %d, gg_end_bank = %d, gg_sky_bank = %d, gg_level_count = %d;" % (b_player, b_sets, b_end, b_sky, len(levels)),
         "const uint8_t gg_beats_bank = %d; const uint8_t *const gg_beats = (const uint8_t *)0x%04X;     // practice mode's song" % pool.at[prac],
         "const GgSong gg_songs[] = {"]
    # the levels in finish.c's bank: read once, through slot 2 (start.c)
    (OUT / "lv_levels.c").write_text("\n".join([H[0], "#pragma bank 13", H[1], "const GgLevel gg_levels[] = {"] + rows + ["};", ""]))
    H += ["    { %d, 0x%04X, %d, 0x%04X }," % (b_songs + b, 0x8000 + a, b_songs + lb if lb >= 0 else 0, 0x8000 + la)
          for b, a, lb, la in songs.values()] + ["};", ""]
    (OUT / "lv_index.c").write_text("\n".join(H))
    (OUT / "levels.txt").write_text("\n".join(names), newline="\n")
    print("%d levels, %d sets; %d banks: %d KB" % (len(levels), len(sets), len(rom) + DATA_BANK, 16 * (len(rom) + DATA_BANK)))


if __name__ == "__main__":
    main()
