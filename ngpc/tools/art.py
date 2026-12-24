"""What the menus and the screens over a level show and play besides the Game Boy's own tiles, in this console's formats (convert.py puts it
into the ROM): the WonderSwan version's (ws/tools/looks.py). An icon: 48 pictures of its cube, 24 of its mini cube, 64 bytes each.
A tile has 3 colours: one with more is two sprites, or a cell of the map and a sprite."""
import struct
from collections import Counter
from itertools import combinations

import numpy as np

import looks as WL
import shades

SFX_GAIN = 1.0
FRONT = 0x2000
OVER_TEXT, OVER_FX = 14, 15     # sprite palettes over a level (finish.c)


def split(sets, n):
    """Counters of colours -> n triples that leave the fewest pixels out"""
    cols = sorted({c for s in sets for c in s})
    cand = list(combinations(cols, 3)) if len(cols) > 2 else [tuple(cols)]
    left = lambda s, t: sum(v for c, v in s.items() if c not in t)
    out, best = [], [10**6] * len(sets)
    while len(out) < n and any(best):
        t = min(cand, key=lambda t: sum(min(b, left(s, t)) for b, s in zip(best, sets)))
        out.append(t)
        best = [min(b, left(s, t)) for b, s in zip(best, sets)]
    return out


def layers(tile, pals):
    """64 colours, 0 see-through -> [(pixels 0..3, palette)], each with what the ones before left"""
    out, rest = [], list(tile)
    while any(rest):
        h = Counter(v for v in rest if v)
        p = max(range(len(pals)), key=lambda i: sum(h[c] for c in pals[i]))
        assert sum(h[c] for c in pals[p]), (h, pals)
        out.append(([1 + pals[p].index(v) if v in pals[p] else 0 for v in rest], p))
        rest = [0 if v in pals[p] else v for v in rest]
    return out


class Art:
    """tiles of colour numbers"""
    def __init__(self):
        self.t, self.h = [], []

    def add(self, name, tiles):
        self.h += ["#define A_%s %du" % (name, len(self.t)), "#define N_%s %du" % (name, len(tiles))]
        self.t += [tuple(t) for t in tiles]


def bgr(*c):
    return ", ".join("0x%03X" % (b >> 4 << 8 | g >> 4 << 4 | r >> 4) for r, g, b in c)


def title(tb):
    """the big buttons: cells of the map and sprites; the ground's 3 rows of 8 cells. Colours: 0..4 the buttons', 5..10 the ground from light
    to dark, 11 black, 12 its line"""
    px = {}
    for n in WL.TB.GRIDS:
        px.update({p: 1 + "123cy".index(c) for p, c in WL.TB.grid_px(n).items()})
    cells = {}
    for (x, y), v in px.items():
        cells.setdefault((x >> 3, y >> 3), [0] * 64)[(y & 7) * 8 + (x & 7)] = v
    ground = [tuple(v + 4 for v in shades.ground_cells()[k >> 1][c >> 1][(k & 1) * 2 + (c & 1)]) for k in range(3) for c in range(8)]
    gset = [Counter(t) for t in ground]
    gp = split([Counter({c: n * (30 if c == 12 else 1) for c, n in s.items()}) for s in gset], 4)       # (the line above all)
    near = lambda v, t: min(t, key=lambda c: abs(c - v) if max(c, v) < 12 else 0 if c == v else 99)
    best = lambda h: max(gp, key=lambda t: sum(h[c] * (30 if c == 12 else 1) for c in t))
    ground = [[near(v, best(h)) for v in t] for t, h in zip(ground, gset)]
    bset = [Counter(v for v in t if v) for t in cells.values()]
    bp = split(bset, 4)
    d, words, cell, sprites = [], {}, [], []

    def tile(t):
        if t not in words:
            words[t] = len(d)
            d.append(t)
        return words[t]
    rest = []
    for (x, y), t in sorted(cells.items(), key=lambda c: (c[0][1], c[0][0])):
        q, p = layers(t, bp)[0]
        cell.append((x, y, tile(tuple(q)), p))
        rest.append((x, y, [0 if q[i] else t[i] for i in range(64)]))
    rest = [r for r in rest if any(r[2])]
    sp = split([Counter(v for v in t if v) for _, _, t in rest], 4) or [(1, 2, 3)]
    for x, y, t in rest:
        for q, p in layers(t, sp):
            sprites.append((x * 8, y * 8, tile(tuple(q)), p))
    n = len(d)
    gw = []
    for t in ground:
        q, p = layers(t, gp)[0]
        assert all(q)
        gw.append(p)
        d.append(tuple(q))
    src = lambda ps, o: [[(ps[i][k] if k < len(ps[i]) else ps[i][0]) - o if i < len(ps) else 0 for k in range(3)] for i in range(4)]
    b, g, s = src(bp, 1), src(gp, 0), src(sp, 1)
    t = "typedef struct { uint8_t x, y, tile, pal; } TitleBit;\n"
    t += "#define TITLE_TILES %du\n#define TITLE_CELLS { %s }\n#define TITLE_SPRITES { %s }\n" % (
        n, ", ".join("{%d,%d,%d,%d}" % c for c in cell), ", ".join("{%d,%d,%d,%d}" % c for c in sprites) or "{0,0,0,0}")
    t += "#define TITLE_SPRITE_N %du\n#define GROUND_WORDS { %s }\n" % (len(sprites), ", ".join(map(str, gw)))
    t += "#define TITLE_PALS { %s }\n#define TITLE_SPRITE_PALS { %s }\n" % (", ".join(str(v) for q in b + g for v in q), ", ".join(str(v) for q in s for v in q))
    print("title: %d cells, %d sprites, %d tiles" % (len(cell), len(sprites), len(d)))
    return b"".join(map(tb, d)), t


def pause(tb):
    """-> tiles, text: the pictures' sprites (dx in tiles' order), 16 palettes"""
    a = Art()
    WL.tile, keep = tuple, WL.tile
    WL.pause(a)
    b = Art()
    WL.over(b)
    WL.tile = keep
    sets = [Counter(v for v in t if v) for t in a.t]
    pals = split([s for s in sets if s], 16)
    d, main, more = [], [], []
    for k, t in enumerate(a.t):
        q = layers(t, pals)
        if not q:
            main.append((255, 0))
        for i, (pix, p) in enumerate(q):
            if i == 0:
                main.append((len(d), p))
            else:
                more.append((k, len(d), p))
            d.append(pix)
    n = len(d)
    col = [(0, 0, 0), *WL.PAUSE_PAL]
    h = a.h + ["#define PAUSE_TILES %du" % n, "#define PAUSE_ART { %s }" % ", ".join("{%d,%d}" % m for m in main),
               "#define PAUSE_MORE { %s }" % ", ".join("{%d,%d,%d}" % m for m in more), "#define PAUSE_MORE_N %du" % len(more),
               "#define PAUSE_PALS %du" % len(pals),
               "#define PAUSE_COLOURS { %s }" % ", ".join("0, " + bgr(*[col[p[min(k, len(p) - 1)]] for k in range(3)]) for p in pals)]
    print("pause: %d tiles, %d sprites, %d palettes" % (n, n, len(pals)))
    # the rest: numbers 1..3 of their palette. The box's: 0 is behind the cell (the other plane)
    first = {}
    for l in b.h:
        w = l.split()
        if w[1].startswith("A_"):
            first[w[1][2:]] = int(w[2][:-1])
            h.append("#define %s %du" % (w[1], n + int(w[2][:-1])))
        elif "COLOURS" not in w[1]:
            h.append(l)
    for i, t in enumerate(b.t):
        o = 3 if first["FX"] <= i < first["BOX"] else 1 if first["BOX"] <= i < first["FONT"] else 5 if i >= first["FONT"] else 0
        t = [max(v - o, 0) for v in t]
        assert max(t) < 4
        d.append(t)
    text, fx = WL.OVER_PAL, WL.FX_PAL
    box = [l for l in b.h if l.startswith("#define BOX_COLOURS")][0].split(None, 2)[2]
    box = [int(v, 16) for v in box.split(",")]
    h.append("#define BOX_COLOURS " + ", ".join("0x%03X" % ((c & 15) << 8 | c & 0xF0 | c >> 8) for c in box))
    h.append("#define FX_COLOURS " + bgr(*fx))
    h += ["#define %s_COLOURS %s" % (n_, bgr(*c)) for n_, c in zip(("NB", "LC", "LC_PRACT"), text)]
    return b"".join(map(tb, d)), "\n".join(h) + "\n"


def make(pool, tb, seg, out):
    """-> C text for levels.c; writes looks.h"""
    def put(d):
        d += bytes(len(d) & 1)
        b, a = pool.put(len(d))
        pool.banks[b][a:a + len(d)] = d
        return a, seg(b)
    WL.tile, keep = tb, WL.tile
    t = "const WsIcon __far ws_icons[] = {\n"
    for d in WL.icons():
        mini = d[48 * 64:]
        t += "    { %d, %d },\n" % put(d[:48 * 64] + b"".join(mini[i:i + 16] + bytes(48) for i in range(0, len(mini), 112)))
    WL.tile = keep
    d, h = title(tb)
    t += "};\nconst uint16_t ws_title_addr = %d;\nconst uint8_t ws_title_bank = %d;\n" % put(d)
    d, h2 = pause(tb)
    t += "const uint16_t ws_over_addr = %d;\nconst uint8_t ws_over_bank = %d;\n" % put(d)
    # the recordings, 12000 a second: both sides, for the two converters
    s = []
    for x in WL.SOUNDS:
        r = np.frombuffer(WL.recording(*x), np.int8).astype(int)
        r = np.clip(np.round(r * SFX_GAIN) + 128, 0, 255).astype(np.uint8).repeat(2).tobytes()
        assert len(r) <= 131072
        a, b = put(r[:65536])
        parts = [(a, b, len(r[:65536]) // 2)]
        if len(r) > 65536:
            a, b = put(r[65536:])
            parts.append((a, b, len(r) // 2 - 32768))
        s.append(parts + [(0, 0, 0)] * (2 - len(parts)))
    t += "const NgSfx __far ng_sfx[] = { %s };\n" % ", ".join("{ {%s}, {%s}, {%s} }" % tuple(", ".join(str(q[k]) for q in p) for k in range(3)) for p in s)
    (out / "looks.h").write_text("// Generated by ngpc/tools/art.py - do not edit\n#include <stdint.h>\n" + h + h2, newline="\n")
    return t
