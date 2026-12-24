#!/usr/bin/env python3
"""Neo Geo Pocket Color level converter (ngpc/README.md): the WonderSwan's (ws/tools/convert.py), in this console's formats.

A tile has 3 colours and see-through. The WonderSwan's pixels are numbers of source colours (48 of the map: SOURCES in ngpc/src/start.c; 64
of the sprites). Each level gets its own 16 palettes a layer, three source numbers each; a tile with more colours takes the nearest ones.
Output: ngpc/gen/data.bin (banks of 64 KB from 0x240000 on), ngpc/gen/levels.c.
Usage: python ngpc/tools/convert.py [level ...]      (default: every level of the game)"""
import contextlib
import hashlib
import io
import json
import pickle
import re
import struct
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "neogeo" / "tools"), str(ROOT / "ws" / "tools"), str(ROOT / "tools")]
import numpy as np

import art
import convert_ws as W
import music_ngpc as music
import shades
from convert_ws import (ART, GBVRAM, GS, GT, ROWS, SRC, Background, Space, beat_list, close_sky, collision_table, hflip, intervals, level_song,
                        song_hz, vflip)

OUT = ROOT / "ngpc" / "gen"
SCREEN_W, PLAYER_X = 160, 32    # (ngpc/include/ws_level.h)
VIEW_AHEAD = 10                 # columns loaded past the camera's (play.c: AHEAD - 2)
AT_START = 16
LIVE = 17
PLAYER_TILES = 4
BANK = 65536
FIRST_SEG = 0x24                # the data's first 64 KB (address >> 16), behind the program. 0x3F: the saves; then the second chip, 0x800000
BGR = lambda c: (c & 15) << 8 | c & 0xF0 | c >> 8 & 15          # the WonderSwan's colours are 0RGB, here 0BGR


def seg(b):
    return FIRST_SEG + b if FIRST_SEG + b < 0x3F else 0x80 + FIRST_SEG + b - 0x3F


def tile_bytes(px):
    """64 pixels 0..3 -> a tile: per row a word, the left pixel in its top bits"""
    return b"".join(struct.pack("<H", sum(px[y * 8 + x] << 14 - 2 * x for x in range(8))) for y in range(8))


W.FRAME_RATE = 4194304 / 70224        # (the song's frames: music.py)
W.tile_bytes = tuple
FIXED = [tuple(t) for t in W.fixed_tiles()]             # (source numbers of the player's palette)
SKY_TILES = W.SKY_TILES
SKY_AT = 512 - SKY_TILES
BLANK_TILE = SKY_AT - 1


def mapword(t, fl=0, pal=0):
    """a map word, and a sprite's: tile, palette, 0x2000: a sprite in front of the level, flips (1: across, 2: upside down; from 16 on: the palette)"""
    return t | (pal | fl >> 4) << 9 | (fl & 1) << 15 | (fl >> 1 & 1) << 14


def sky_tiles():
    return b"".join(tile_bytes([max(v - 1, 0) for v in t]) for t in W.SQUARES)          # 1: P2, 2: P1


def sky_maps():
    return b"".join(struct.pack("<H", mapword(SKY_AT + (v & 1023), v >> 14 & 3)) for m in W.SQUARE_MAPS for v in m)


# ---------------------------------------------------------------- three colours a tile
def channels(w):
    return np.array([w >> 8 & 15, w >> 4 & 15, w & 15], float) * 17


def sources(p, g, looks=((0, 31, 0), (0, 31, 31))):
    """the 48 colours of the map at a colour step, as start.c works them out"""
    sky = channels(p[15])
    p = [channels(v) for v in p]
    for i, c in zip((5, 11), looks):
        p[i] = np.minimum(np.array(c) * 255 / 31 + sky / 4, 255)
    line = p[3]
    m = [sky * 0] + [sky * k / 16 for k in (13, 11, 8, 6, 3)] + [sky * 0] + [sky + (line - sky) * k / 16 for k in (5, 8)]
    m += [line, p[5], p[5] * .75, p[5] * .5, p[11], p[11] * .75, sky]
    return np.array(p + [channels(v) for v in g] + m)


ALIAS = {16: 0, 32: 0, 23: 2, 24: 8, 38: 2, 41: 3, 42: 5, 45: 11, 47: 15}      # the same colour has one number


def pack(want, dist, n, fixed=()):
    """want: {tile: Counter of source numbers}, dist[a, b]: how different -> n triples, {tile: (palette, {source: 1..3})}"""
    sets = Counter()
    for h in want.values():
        sets[tuple(sorted(h.items()))] += 1
    keys = list(sets)
    cand = sorted({tuple(sorted(c)) for k in keys for c in combinations([s for s, _ in k], min(3, len(k)))})
    many = Counter()
    for k in keys:
        many[frozenset(s for s, _ in k)] += sum(c for _, c in k)
    if len(cand) > 1500:            # those that keep the most
        cand = sorted(cand, key=lambda c: -sum(v for s, v in many.items() if set(c) <= s))[:1500]
    # small sets joined: they can share a palette
    small = [tuple(s) for s in many if len(s) < 3]
    cand += sorted({tuple(sorted(set(a) | set(b))) for a in small for b in small if len(set(a) | set(b)) == 3})
    cand = list(dict.fromkeys(list(fixed) + cand))
    M = np.zeros((len(keys), dist.shape[0]))
    for i, k in enumerate(keys):
        for s, c in k:
            M[i, s] = c
    near = np.array([dist[:, list(c)].min(1) for c in cand])        # by palette, source
    err = M @ near.T
    chosen = list(range(len(fixed)))
    best = err[:, chosen].min(1) if chosen else np.full(len(keys), 1e18)
    while len(chosen) < min(n, len(cand)):
        t = np.minimum(err, best[:, None]).sum(0)
        chosen.append(int(t.argmin()))
        best = np.minimum(best, err[:, chosen[-1]])
    for _ in range(3):              # each one again, the others given
        for i in range(len(fixed), len(chosen)):
            rest = err[:, chosen[:i] + chosen[i + 1:]].min(1)
            chosen[i] = int(np.minimum(err, rest[:, None]).sum(0).argmin())
    out = {}
    trip = [cand[i] for i in chosen]
    for t, h in want.items():
        k = keys.index(tuple(sorted(h.items())))
        p = int(err[k, chosen].argmin())
        out[t] = p, {s: 1 + int(dist[s, list(trip[p])].argmin()) for s in h}
    return trip, out, float(err[:, chosen].min(1).sum() / max(M.sum(), 1))


def pack_cells(bg, swapped, track):
    """the background's tiles with their palettes in place of the WonderSwan's; -> 16 palettes"""
    want, off = {}, {0: 0, 2: 16, 3: 32}
    lists = [q for col in bg.cells for q in col] + [s[1] for s in swapped]
    for q in lists:
        for frames, g, fl in q:
            if frames[0] != "sky":
                h = want.setdefault((frames, g), Counter())
                for f in frames:
                    for v in f:
                        if v:
                            h[ALIAS.get(v + off[g], v + off[g])] += 1
    xs = [x for x, _, _ in track]
    long = np.array([max(b - a, 1) for a, b in zip(xs, xs[1:])] + [160], float)
    S = np.array([sources(p, g) for _, p, g in track])              # step, source, rgb
    d = S[:, :, None] - S[:, None]
    dist = np.tensordot(long / long.sum(), np.minimum((d * d * np.array([.3, .59, .11])).sum(3), 9000), 1)
    trip, out, err = pack({k: h for k, h in want.items() if h}, dist, 16)
    bg.err = err

    def new(q):
        r = []
        for frames, g, fl in q:
            if (frames, g) in out:
                p, m = out[frames, g]
                m = {v: m[ALIAS.get(v + off[g], v + off[g])] for v in {v for f in frames for v in f if v}}
                m[0] = 0
                r.append((tuple(tuple(m[v] for v in f) for f in frames), p, fl))
            else:
                r.append((("sky",), 0, 0))
        return tuple(r)
    bg.cells = [[new(q) for q in col] for col in bg.cells]
    bg.swaps = [(c, r, k, new(q)) for c, r, k, q in bg.swaps]
    return trip


# the sprites' first palettes, the same in every level: the player's, then those of FIXED
OWN = [(1, 2, 3)]
for _t in FIXED:
    _s = {v for v in _t if v}
    assert len(_s) <= 3, _s
    if not any(_s <= set(p) for p in OWN):
        OWN.append(tuple(sorted(_s)))
_more = [p for p in OWN if not any(set(p) < set(q) for q in OWN)]
OWN = [tuple(p) + (p[-1],) * (3 - len(p)) for p in _more]


def fixed_pal(t):
    s = {v for v in t if v}
    return next(i for i, p in enumerate(OWN) if s <= set(p))


FIXED_PAL = [fixed_pal(t) for t in FIXED]
FIXED2 = [tuple(OWN[p].index(v) + 1 if v else 0 for v in t) for t, p in zip(FIXED, FIXED_PAL)]


def sprite_sources():
    """the sprites' 64 source colours: 16 of the player's palette (sprite_palette, his shades with the first look), 48 of the objects'"""
    p = W.sprite_palette()
    one, two = 0x0F0, 0x0FF
    part = lambda c, t: ((c & 0xF0F) * t >> 2 & 0xF0F) | ((c & 0x0F0) * t >> 2 & 0x0F0)
    p[1], p[2] = two, one
    p[6], p[7], p[8], p[9] = part(one, 3), part(one, 2), part(two, 3), one + ((0xFFF - one) >> 1 & 0x777)
    return [channels(v) for v in p + shades.colours()]


def pack_sprites(tiles, shown):
    """-> tiles of 0..3, {(tile, palette, flips): (tile, flips and palette)}, the 16 palettes"""
    want = {}
    for _, _, _, st, _ in shown:
        for s in st:
            for _, _, t, f in s:
                base = 0 if f >> 4 == 0 else 16 * (f >> 4) - 32
                want[t, f >> 4] = Counter(v + base for v in tiles[t] if v)
    S = np.array(sprite_sources())
    d = S[:, None] - S[None]
    trip, out, _ = pack(want, (d * d * np.array([.3, .59, .11])).sum(2), 16, OWN)
    new, no, moved = [], {}, {}
    for (t, g), (p, m) in out.items():
        base = 0 if g == 0 else 16 * g - 32
        px = tuple(m[v + base] if v else 0 for v in tiles[t])
        for f, h in ((0, lambda q: q), (1, hflip), (2, vflip), (3, lambda q: vflip(hflip(q)))):
            v = tuple(h(px))
            if v in no:
                break
        else:
            f, no[px] = 0, len(new)
            v = px
            new.append(px)
        for k in range(4):
            moved[t, g, k] = no[v], k ^ f | p << 4
    return new, moved, trip


def colour_track(name, objs, end_x):
    return W.colour_track(name, objs, end_x)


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
    pal = colour_track(name, objs, end_x)
    bg_pal = pack_cells(bg, swapped, pal)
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
    # three colours a tile
    tiles_s, moved, spr_pal = pack_sprites(tiles_s, shown)
    shown = [(x, y, k, [[(dx, dy, *moved[t, f >> 4, f & 3]) for dx, dy, t, f in s] for s in st], o) for x, y, k, st, o in shown]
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
    spr = Space(first_spr, BLANK_TILE, range(first_spr, BLANK_TILE))
    place_s = {}
    for a, b, t in sorted((max(a, 0), b, t) for t, iv in spr_iv.items() for a, b in iv):
        s = spr.take(a, b)
        if s is None:
            raise SystemExit("%s: no room for sprites at column %d" % (name, a))
        place_s.setdefault(t, []).append((a, b, s))
    spr_top = max([first_spr - 1] + [s for v in place_s.values() for _, _, s in v]) + 1
    bgs = Space(spr_top, BLANK_TILE, range(spr_top, BLANK_TILE))
    place_t = {0: [(-99, 1 << 30, BLANK_TILE)]}
    most_t = 0
    for a, b, t in sorted((max(a, 0), b, t) for t, iv in tile_iv.items() for a, b in iv):
        s = bgs.take(a, b)
        if s is None:
            raise SystemExit("%s: no room for background tiles at column %d" % (name, a))
        most_t = max(most_t, s - spr_top + 1)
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
            while j < len(plain) and plain[j][1] == plain[j - 1][1] + 1:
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
    peak = max([rec_n[0] and 0] + [sum(len(d or b"") for _, _, _, d in rec[a:b]) // 16 for a, b in zip(rec_n, rec_n[1:])])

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
        # number, the smallest and largest dx, dy; then as the chip's sprites (behind the player, before the level): tile and flips, dx, dy
        # (counted from the first line shown), palette (tools/lib.py draw_objects)
        xs, ys = [i[0] for i in lst] or [0], [i[1] for i in lst] or [0]
        assert max(xs) - min(xs) <= 72 and max(ys) - min(ys) <= 72
        b = struct.pack("<Bbbbbx", len(lst), min(xs), max(xs), min(ys), max(ys))
        for dx, dy, t, f in lst:
            w = mapword(t, f)
            b += struct.pack("<HbbBx", w & 0xC1FF | 0x1800, dx, dy, w >> 9 & 15)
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
    song = level_song(name)
    beats = beat_list(song, song_hz(song)) if song else b"\xff\xff\0"
    lc = (ROOT / "src" / "level_collision.c").read_text()
    saws = int(re.search(r"\{ level_col_%s, \w+, \d+, \d+, (\d)," % name, lc).group(1))     # (bg_level_info)
    print("%s: colours off by %.0f; %d cells with GDA's pieces; %d columns, top row %d; background: %d tiles (%d animated, at most %d at once), %d places, "
          "%d different cells; sprites: %d tiles, up to %d; %d objects, %d touchable; most tiles a column: %d; colour steps %d%s"
          % (name, bg.err ** .5, gda, w, top, len(tiles), sum(len(t) > 1 for t in tiles), anim_peak, most_t, len(cell_no), len(tiles_s), spr_top,
             len(shown), n_logic, peak, len(pal), "; mirrored sections" if any(o == O["OBJ_MIRROR_PORTAL"] for _, _, o in objs) else ""))
    return dict(name=name, w=w, end_x=end_x, top=top, flags=flags, saws=saws, song=song, rec=rec, rec_n=rec_n, cells=cells, vmap=vmap,
                map=[bytes(c) for c in cols], n_swap=len(swapt), swaps=swaps, inst=inst, defs=bytes(defs), def_at=def_at,
                bg_pal=bg_pal, spr_pal=spr_pal, logic=logic, n_logic=n_logic, pal=pal, beats=beats, coltab=bytes(collision_table(novel)))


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


def level_data(L, pool, base):
    """what stays in the ROM window while a level plays (struct WsLevel's pointers): its bytes at address base of a bank"""
    d, at = bytearray(), {}

    def put(name, b):
        at[name] = base + len(d)
        d.extend(b + bytes(len(b) & 1))
    put("recn", struct.pack("<%dH" % len(L["rec_n"]), *L["rec_n"]))
    put("trip", b"".join(bytes(v * 2 for v in p + (p[-1],) * (3 - len(p))) for t in (L["bg_pal"], L["spr_pal"]) for p in (t + [(0, 0, 0)] * 16)[:16]))
    put("logic", L["logic"])
    put("beats", L["beats"])
    put("coltab", L["coltab"])
    put("swaps", L["swaps"])
    put("vcol", b"".join(struct.pack("<HH", pool.at[c][1], seg(pool.at[c][0])) for c in L["vmap"]))
    put("mcol", b"".join(struct.pack("<HH", pool.at[c][1], seg(pool.at[c][0])) for c in L["map"]))
    put("defs", L["defs"])
    ptr = {}
    for (kind, ptrs), _ in L["def_at"].items():
        ptr[kind, ptrs] = base + len(d)
        d.extend(struct.pack("<%dH" % len(ptrs), *[at["defs"] + p for p in ptrs]))
    for name, part in zip(("obj", "deco"), L["inst"]):
        put(name, b"".join(struct.pack("<HHHH", x, y, ptr[key], key[0]) for x, y, key in part) + struct.pack("<4H", 0x7000, 0, 0, 0))
    grounds = list(dict.fromkeys(v for _, _, v in L["pal"]))
    put("ground", b"".join(struct.pack("<16H", *map(BGR, g)) for g in grounds))
    where = {v: i for i, v in enumerate(grounds)}
    put("pal", b"".join(struct.pack("<18H", x, *map(BGR, p), at["ground"] + 32 * where[g]) for x, p, g in L["pal"]) + struct.pack("<18H", 0xFFFF, *[0] * 17))
    return bytes(d), at


def one_level(n):
    s = io.StringIO()
    with contextlib.redirect_stdout(s):
        r = convert(n)
    return r, s.getvalue()


def level_kept(n):
    """one_level, kept in ngpc/gen until something it comes from changes"""
    h = hashlib.sha256(Path(__file__).read_text().split("\ndef level_kept(")[0].encode())
    data = ROOT / "levels" / "level_data"
    for f in sorted([f for d, p in ((ROOT / "src", "**/*.c"), (ROOT / "include", "*.h"), (ROOT / "tools", "*.py"), (ROOT / "ws/art", "*.*")) for f in d.glob(p)] +
                    [ROOT / "ws/tools" / (m + ".py") for m in ("shades", "looks", "shared", "gbc_tiles", "convert")] +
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


def end_particles():
    """convert.py's, with this console's words"""
    d, out = W.end_particles(), b""
    for i in range(0, len(d), 6):
        y, x, a, b = struct.unpack_from("<BBHH", d, i)
        w = [mapword(v & 511, (v >> 14) | FIXED_PAL[(v & 511) - PLAYER_TILES] << 4) | 0x2000 if v else 0 for v in (a, b)]
        out += struct.pack("<BBHH", y, x, *w)
    return out


def main():
    text = (ROOT / "src" / "assets.c").read_text()
    order = re.findall(r"&level_(\w+)", text.split("game_levels[] = {")[1].split("};")[0])
    names = sys.argv[1:] or [n for n in order if not re.fullmatch(r"test\d*", n)]
    OUT.mkdir(parents=True, exist_ok=True)
    pool = Pool()
    levels = []
    with ProcessPoolExecutor(5) as ex:
        for r, s in ex.map(level_kept, names):
            print(s, end="", flush=True)
            levels.append(r)
    W.tile_bytes = tile_bytes
    W.PLAYER_X = PLAYER_X
    player = len(pool.banks)
    pool.banks.append(bytearray(W.player_images()))
    start = pool.add(sky_tiles() + b"".join(map(tile_bytes, FIXED2)))
    sky = pool.add(sky_maps())
    for L in levels:
        pool.add(L["cells"])
        for c in L["vmap"] + L["map"]:
            pool.add(c)
        for _, _, _, d in L["rec"]:
            if d:
                pool.add(d)
    ends = pool.add(end_particles())
    songs = music.songs()
    for d, _, _ in songs.values():
        assert len(d) <= BANK
        pool.add(d)
    pool.place()
    out = []
    for L in levels:
        rec = b"".join(struct.pack("<BBHHH", kind, k, 0xA000 + s * 16, *((0, 0) if d is None else (pool.at[d][1], seg(pool.at[d][0]))))
                       + struct.pack("<H", len(d or b"")) for kind, k, s, d in L["rec"])
        assert len(rec) <= BANK
        rb, ra = pool.put(len(rec))
        pool.banks[rb][ra:ra + len(rec)] = rec
        size = len(level_data(L, pool, 0)[0])
        assert size <= BANK, (L["name"], size)
        b, a = pool.put(size)
        d, at = level_data(L, pool, a)
        pool.banks[b][a:a + size] = d
        cb, ca = pool.at[L["cells"]]
        out.append("    { %s },  // %s" % (", ".join(str(v) for v in (
            seg(b), seg(rb), seg(cb), L["top"], L["n_logic"], list(songs).index(L["song"]) if L["song"] else 255, L["flags"], L["saws"], L["n_swap"], L["w"], L["end_x"], len(L["rec_n"]), ra, ca,
            at["recn"], at["logic"], at["beats"], at["coltab"], at["swaps"], at["vcol"], at["mcol"], at["obj"], at["deco"], at["pal"], at["trip"])), L["name"]))
    sb, sa = pool.at[start]
    t = "// Generated by ngpc/tools/convert.py - do not edit\n#include \"ws_level.h\"\n"
    t += "const WsLevel __far ws_levels[] = {\n%s\n};\nconst uint8_t ws_level_count = %d;\n" % ("\n".join(out), len(levels))
    t += "const uint8_t ws_player_bank = %d, ws_start_bank = %d;\nconst uint16_t ws_start_addr = %d, ws_start_len = %d;\n" % (seg(player), seg(sb), sa, len(start))
    t += "const uint8_t ws_sky_bank = %d;\nconst uint16_t ws_sky_addr = %d;\n" % (seg(pool.at[sky][0]), pool.at[sky][1])
    t += "const uint8_t ws_end_bank = %d;\nconst uint16_t ws_end_addr = %d;\n" % (seg(pool.at[ends][0]), pool.at[ends][1])
    t += "const uint16_t __far ws_spr_pal[16] = { %s };\n" % ", ".join("0x%03X" % BGR(v) for v in W.sprite_palette())
    t += "const uint16_t __far ws_obj_pal[48] = { %s };\n" % ", ".join("0x%03X" % BGR(v) for v in shades.colours())
    t += "const WsSong __far ws_songs[] = {\n%s};\n" % "".join("    { %d, 0, %d, %d },  // %s\n" % (
        seg(pool.at[d][0]), 0xFFFF if l is None else pool.at[d][1] + l, pool.at[d][1], n) for n, (d, l, _) in songs.items())
    # the Game Boy's numbers of the songs (furnace_songs.h), their names in the music room
    fur = (ROOT / "include" / "furnace_songs.h").read_text(encoding="utf8")
    ids = [n.lower() for n, v in re.findall(r"#define FUR_(\w+) (\d+)\n", fur)[2:]]
    titles = re.findall(r'"([^"]+)"', re.search(r"FUR_SONG_NAMES \{(.*?)\}", fur)[1])
    assert len(ids) == len(titles) and set(ids) == set(songs), set(ids) ^ set(songs)
    t += "const uint8_t __far ws_fur_song[] = { %s };\n" % ", ".join(str(list(songs).index(n)) for n in ids)
    t += "".join('static const char __far name_%d[] = "%s";\n' % x for x in enumerate(titles))
    t += "const char __far * const __far fur_names[] = { %s };\n" % ", ".join("name_%d" % k for k in range(len(ids)))
    t += "const uint8_t __far ws_music_id[] = { %s };\nconst uint8_t __far ws_music_n = %d;\n" % (", ".join(map(str, range(len(ids)))), len(ids))
    t += art.make(pool, tile_bytes, seg, OUT)
    (OUT / "levels.c").write_text(t, newline="\n")
    words = [mapword(PLAYER_TILES + i, p << 4) for i, p in enumerate(FIXED_PAL)]
    (OUT / "fixed.h").write_text("// Generated by ngpc/tools/convert.py - do not edit\n#define SKY_N %du\n#define FIX_WORDS { %s }\n" % (SKY_TILES, ", ".join(map(hex, words))), newline="\n")
    assert all(len(b) <= BANK for b in pool.banks) and len(pool.banks) <= 59, len(pool.banks)
    (OUT / "data.bin").write_bytes(b"".join(bytes(b).ljust(BANK, b"\xff") for b in pool.banks))
    print("%d levels: %d banks, %.1f MB" % (len(levels), len(pool.banks), len(pool.banks) / 16))


if __name__ == "__main__":
    main()
