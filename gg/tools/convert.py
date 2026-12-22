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
Usage: python gg/tools/convert.py [level ...]
"""
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gg" / "tools"), str(ROOT / "tools")]
import bg_stream as BS
import build_bg_tiles as BG
import gg_convert as GC
import gg_sprites as GS

OUT = ROOT / "gg" / "gen"
SPEED = 714
VIEW_AHEAD = 10          # columns loaded past the camera's (gameplay.c VIEW_MT_W)
LIVE = 13                # columns a background tile keeps its place, from its loading
PLAYER_TILES = 4
FIXED_PAIRS = 34         # kept free for what every level shows: %, ATTEMPT, death effect
NT_TILES = 448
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
    trig = sorted((x, o, y) for x, y, o in objs if o >= 128)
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
    fp, cam, k, frame = 0, 0, 0, 0
    while cam < end_x:
        fp += SPEED
        cam = fp >> 8
        frame += 1
        hit = False
        while k < len(trig) and cam + 160 >= trig[k][0]:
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
            start, left, total = dict(cur), t, t
        if left:
            left -= 1
            for n, b in col.target.items():
                if b == 0x8000 or start[n] == 0x8000 or not left:
                    cur[n] = b
                else:
                    cur[n] = word([s + (e - s) * (total - left) // total for s, e in zip(rgb(start[n]), rgb(b))])
        if frame & 1 or hit:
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
def parallax_px():
    text = (ROOT / "src" / "graphics" / "bg_parallax_data_0.c").read_text()
    return GC.gb_tiles(GC.c_bytes(text, "bg_parallax_phases_0")[:768])


GND_TOP, GND_BOT = [0, 1, 1, 1, 1, 1, 1, 2], [3, 4, 4, 4, 4, 4, 4, 5]
GND_LOOK = {2: 0, 6: 0, 1: 1, 5: 1, 136: 2, 137: 2}


class Background:
    def __init__(self, name, cols, novel):
        self.lay = lay = GC.Layout(name, GC.used_colours(ART, name, cols, novel))
        art = ROOT / "levels" / "chr_data" / "game_art"
        ground = [lay.bake(p, 4) for p in GC.gb_tiles((art / "menu_ground_tiles.bin").read_bytes())]
        par = [lay.bake(p, 3) for p in parallax_px()]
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
        # cells[c][r]: 4 x (frames, palette group, flips) with r 0..64 (64: the ground row)
        self.cells = []
        for c, col in enumerate(cols):
            tx = (c & 3) * 2
            out = []
            for r in range(ROWS + 1):
                m = col[r] if r < ROWS else 136
                if m in GND_LOOK and m not in novel:
                    k = GND_LOOK[m]
                    a, b = GND_TOP[tx:tx + 2], GND_BOT[tx:tx + 2]
                    ids = (b + b, b + a, a + b)[k]
                    out.append([((ground[t],), 0, 2 if k == 1 else 0) for t in ids])
                    continue
                ty = ((r + 1) % 3) * 16
                qs = look(m, c)
                out.append([(q[0], q[1], 0) if q else ((par[ty + tx + (i & 1) + (i >> 1) * 8],), 0, 0)
                            for i, q in enumerate(qs)])
            self.cells.append(out)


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
            return 3, st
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

    pair_data, pair_no = [], {}

    def pair_of(key):
        rows = GS.pair_pixels(GBVRAM, key)
        px = [lay.spr_index(key[2], v) for r in rows for v in r]
        d = tile_bytes(px[:64]) + tile_bytes(px[64:])
        if d not in pair_no:
            pair_no[d] = len(pair_data)
            pair_data.append(d)
        return pair_no[d]
    shown = []
    for x, y, o in sorted(objs, key=lambda t: t[0]):
        if o >= 128 or o == O["OBJ_LEVEL_END"]:
            continue
        v = views(o)
        if v:
            shown.append((x, y, v[0], [[(dx, dy, pair_of(k)) for dx, dy, k in s] for s in v[1]]))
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

    # ------------ background tiles
    tile_no, tiles = {}, []           # frames -> number

    def tile_of(frames, fl):
        """(number, flips) of a tile: one of its flipped versions may be there already"""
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
            q4 = []
            for frames, g, fl in col[r]:
                t, f = tile_of(frames, fl)
                q4.append((t, g, f))
                use.setdefault(t, set()).add(c)
            out.append(tuple(q4))
        cellt.append(out)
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
    spr_top = max(s for v in place_p.values() for _, _, s in v) + 2
    bgs = Space(spr_top, NT_TILES, list(range(256, NT_TILES)) + list(range(255, spr_top - 1, -1)))
    place_t = {}
    for a, b, t in sorted((max(a, 0), b, t) for t, iv in tile_iv.items() for a, b in iv):
        s = bgs.take(a, b)
        if s is None:
            raise SystemExit("%s: no room for background tiles at column %d" % (name, a))
        place_t.setdefault(t, []).append((a, b, s))

    def at(places, c):
        return next(s for a, b, s in places if a <= c <= b)

    # ------------ tile data and uploads
    blob, where = bytearray(), {}

    def store(d):
        if d not in where:
            if (len(blob) % 16384) + len(d) > 16384:
                blob.extend(b"\0" * (16384 - len(blob) % 16384))
            where[d] = len(blob)
            blob.extend(d)
        return where[d]
    ups = {}
    anim_free, anim_peak = {k: -1 for k in range(160)}, 0
    for t, pl in place_t.items():
        fr = tiles[t]
        for a, b, s in pl:
            col = max(a - VIEW_AHEAD, 0)
            if len(fr) == 1:
                ups.setdefault(col, []).append((1, s, store(tile_bytes(fr[0]))))
            else:
                ups.setdefault(col, []).append((3, s, store(b"".join(tile_bytes(f) for f in fr)), b))
    for p, pl in place_p.items():
        for a, b, s in pl:
            ups.setdefault(a, []).append((2, s, store(pair_data[p])))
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
    # record, 8 bytes: VRAM command, bank (main adds the tiles' first), address, blocks of 32 bytes, kind (0 load,
    # 1 load + animated from now on, 2 no longer animated), animation table entry
    rec, rec_n = bytearray(), []
    lastc = max(list(ups) + list(offs))
    peak_up = 0
    for col in range(lastc + 1):
        for k in offs.get(col, []):
            rec += struct.pack("<HBHBBB", 0, 0, 0, 0, 2, k)
        L = ups.get(col, [])
        if col:
            peak_up = max(peak_up, sum(2 if u[0] == 2 else 1 for u in L))
        for u in L:
            rec += struct.pack("<HBHBBB", u[1] * 32 | 0x4000, u[2] >> 14, 0x8000 | (u[2] & 0x3FFF),
                               2 if u[0] == 2 else 1, int(u[0] == 3), u[3] if u[0] == 3 else 0)
        rec_n.append(len(rec) // 8)

    # ------------ metatiles: sets of 256, planar
    sets, col_set, vmap = [{}], [], bytearray()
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
        vmap += b + bytes(64 - len(b))
    set_blob = bytearray()
    for s in sets:
        L = sorted(s, key=s.get)
        L += [(0, 0, 0, 0)] * (256 - len(L))
        for q in range(4):
            set_blob += bytes(m[q] & 255 for m in L) + bytes(m[q] >> 8 for m in L)

    # ------------ object draw lists: one bank
    defs, def_at, items_at = bytearray(), {}, {}

    def items(lst):
        b = bytes([len(lst)]) + b"".join(struct.pack("<bbB", dy, dx, t) for dx, dy, t in lst)
        if b not in items_at:
            items_at[b] = len(defs)
            defs.extend(b)
        return items_at[b]
    inst = []
    for x, y, kind, st in shown:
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
        inst.append((x, y, key))
    head = 8 * (len(inst) + 1)
    base = 0x8000 + head
    tabs = {}
    for key, (kind, ptrs, one) in def_at.items():
        tabs[key] = len(defs)
        defs.extend(b"".join(struct.pack("<H", base + p) for p in (ptrs or [one])))
    ob = bytearray()
    for x, y, key in inst:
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
    pal = b"".join(struct.pack("<32H", *p0, *p1) for x, p0, p1 in track)
    pal_x = struct.pack("<%dH" % (len(track) + 1), *[t[0] for t in track], 0xFFFF)
    beats = beat_list(name, song_hz(name))
    coltab = bytearray(collision_table(novel))
    files = {"tiles": bytes(blob), "sets": bytes(set_blob), "vmap": bytes(vmap), "map": raw, "obj": bytes(ob), "rec": bytes(rec),
             "pal": pal}
    misc = {"recn": struct.pack("<%dH" % len(rec_n), *rec_n), "cset": bytes(col_set), "logic": logic,
            "beats": beats, "coltab": bytes(coltab), "palx": pal_x}
    print("%s: %d columns, top row %d; background: %d tiles (%d animated, at most %d at once), %d tile sets; "
          "sprites: %d pairs, tiles up to %d; %d objects, %d touchable; most tiles a column: %d; "
          "colour steps %d; pal1 extra %s; %d KB"
          % (name, w, top, len(tiles), sum(len(t) > 1 for t in tiles), anim_peak, len(sets), len(pair_data), spr_top,
             len(inst), n_logic, peak_up, len(track), extra, sum(map(len, files.values())) // 1024))
    return dict(name=name, w=w, top=top, files=files, misc=misc, n_logic=n_logic, cols=len(rec_n),
                map_top=top, extra=len(extra))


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
    out = bytearray()
    for g in range(2):
        for i in range(256):
            m = im.get(i, [blank] * 4)
            tilted = 64 <= i < 128 or 192 <= i < 197 or 200 <= i < 205 or 213 <= i < 216 or 240 <= i < 243
            if g and tilted:
                m = flip_y(m)
            out += b"".join(tile_bytes(x) for x in m)
    return bytes(out)


def main():
    names = sys.argv[1:] or ["clubstep", "electromanadventures"]
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("lv_*"):
        f.unlink()
    bank = [2]
    H = ["/* Generated by gg/tools/convert.py - do not edit */", "#include \"gglevel.h\"", ""]
    rows = []
    for i, n in enumerate(names):
        r = convert(n, i)
        banks = {}
        rec = bytearray(r["files"]["rec"])
        for k in range(2, len(rec), 8):
            rec[k] += bank[0]               # (the tiles are the level's first file)
        r["files"]["rec"] = bytes(rec)
        for tag, d in r["files"].items():
            banks[tag] = bank[0]
            for k in range(0, len(d), 16384):
                fn = "lv_%d_%s_%d" % (i, tag, k // 16384)
                (OUT / (fn + ".bin")).write_bytes(d[k:k + 16384])
                (OUT / (fn + ".c")).write_text(
                    "#pragma bank %d\n#include <gbdk/platform.h>\n#include <gbdk/incbin.h>\nINCBIN(%s, \"gg/gen/%s.bin\")\n"
                    % (bank[0], fn, fn))
                bank[0] += 1
        off, m = {}, bytearray()
        for tag, d in r["misc"].items():
            off[tag] = 0x8000 + len(m)
            m += d
        assert len(m) <= 16384
        fn = "lv_%d_misc_0" % i
        (OUT / (fn + ".bin")).write_bytes(bytes(m))
        (OUT / (fn + ".c")).write_text("#pragma bank %d\n#include <gbdk/platform.h>\n#include <gbdk/incbin.h>\nINCBIN(%s, \"gg/gen/%s.bin\")\n" % (bank[0], fn, fn))
        banks["misc"] = bank[0]
        bank[0] += 1
        rows.append("    { %d, %d, %d, %d, %s, %s }," % (
            r["w"], r["top"], r["cols"], r["n_logic"],
            ", ".join(str(banks[t]) for t in ("tiles", "sets", "vmap", "map", "obj", "rec", "pal", "misc")),
            ", ".join("0x%04X" % off[t] for t in ("recn", "cset", "logic", "beats", "coltab", "palx"))))
    d = player_images()
    H += ["const uint8_t gg_player_bank = %d;" % bank[0]]
    for k in range(4):
        fn = "lv_player_%d" % k
        (OUT / (fn + ".bin")).write_bytes(d[k * 16384:(k + 1) * 16384])
        (OUT / (fn + ".c")).write_text("#pragma bank %d\n#include <gbdk/platform.h>\n#include <gbdk/incbin.h>\nINCBIN(%s, \"gg/gen/%s.bin\")\n" % (bank[0], fn, fn))
        bank[0] += 1
    assert bank[0] <= 56, bank[0]
    H += ["const GgLevel gg_levels[] = {"] + rows + ["};", ""]
    (OUT / "lv_index.c").write_text("\n".join(H))
    print("banks up to", bank[0] - 1)


if __name__ == "__main__":
    main()
