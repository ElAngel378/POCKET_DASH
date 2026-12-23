#!/usr/bin/env python3
"""Neo Geo level converter (neogeo/README.md): everything a level shows, worked out at build time.

What the levels look like comes from the WonderSwan version's converter (ws/tools/convert.py, shades.py), which reads the GBC game's
own data. Here it becomes 16 x 16 tiles of 16 colours in the sprite ROM (all of them there all the time: nothing is loaded while
playing), a level's block is one tile, and its objects are strips of tiles.
  colours   a level's pixels are numbers of source colours (48, SOURCES); every tile's go into one of a few palettes. The game works
            out the sources as the level's colours change, and the palettes from them (pal_from)
Output: neogeo/gen/data.s, tiles.bin (the C ROMs' 4 bit planes put in order by build.py), gen/data.h.
Usage: python neogeo/tools/convert.py [level ...]      (default: every level of the game)"""
import contextlib
import hashlib
import io
import pickle
import re
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ws" / "tools"), str(ROOT / "tools")]
import numpy as np

import convert_ws as W
import shades
GS, GT, SRC, GBVRAM, ROWS = W.GS, W.GT, W.SRC, W.GBVRAM, W.ROWS
OUT = ROOT / "neogeo" / "gen"
SCREEN_W = 320
DEEP = 6                        # rows of ground below the level
WALL_SHOWN = 48                 # of the end wall, once the view stands (neogeo/src/game.h)

# ---------------------------------------------------------------- colours: 15 bits, as on the GBC (red lowest)
# the sources: 0..15 convert.PAL, 16..31 the ground's, 32..47 shades.MAP_PAL's; the same colour has one number only
ALIAS = {16: 0, 32: 0, 23: 2, 24: 8, 38: 2, 41: 3, 42: 5, 45: 11, 47: 15}


def rgb15(c):
    return [c & 31, c >> 5 & 31, c >> 10 & 31]


def to15(c):
    """(r, g, b) 0..255 -> 15 bits"""
    return sum(((v * 31 + 127) // 255) << s for v, s in zip(c, (0, 5, 10)))


def darker(top, above, f, plain):
    """`plain`, unless it can hardly be told from the shade above it: then a step darker (32 steps a channel: rarely)"""
    light = lambda c: sum(v * k for v, k in zip(rgb15(c), (.3, .59, .11)))
    while plain and light(above) - light(plain) < max(.06 * light(top), .3):
        plain = sum(max(0, v - 1) << s for v, s in zip(rgb15(plain), (0, 5, 10)))
    return plain


def colour_track(name, objs, end_x):
    """convert.py's, with all 15 bits"""
    keep = W.ws_colour, W.darker, W.keep_shades
    W.ws_colour, W.darker = (lambda c: c & 0x7FFF), darker
    try:
        return W.colour_track(name, objs, end_x)
    finally:
        W.ws_colour, W.darker, W.keep_shades = keep


# ---------------------------------------------------------------- objects
O = SRC.obj
COINS = [O["OBJ_COIN1"], O["OBJ_COIN2"], O["OBJ_COIN3"]]
ORBS = [O["OBJ_ORB_YELLOW"], O["OBJ_ORB_BLUE"], O["OBJ_ORB_PINK"]]
MIRRORS = [O["OBJ_MIRROR_PORTAL"], O["OBJ_MIRROR_EXIT"]]


def views(o, rings):
    """(kind, [state: [(dx, dy, GBC sprite pair)]]) of an object, None: nothing to see. Kinds: 0 one state, 1 decoration, 2 animated, 3.. coins"""
    k = GS.Sources.key
    if o in COINS:
        L, R, X = (0, 2, 4, 6, 7, 9), (1, 3, 5, None, 8, 10), (0, 0, 0, 4, 0, 0)
        st = []
        for f in range(6):
            s = [(X[f], 0, (1, SRC.coin_base + 2 * L[f], 3, 0, 0))]
            if R[f] is not None:
                s.append((8, 0, (1, SRC.coin_base + 2 * R[f], 3, 0, 0)))
            st.append(s)
        return 3 + COINS.index(o), st + [[]]                # (the last: taken)
    if o in (O["OBJ_MINI_PORTAL"], O["OBJ_GROW_PORTAL"]):
        g = o == O["OBJ_GROW_PORTAL"]
        A, B = SRC.mini_a, SRC.mini_b
        mx, my, mt = (0, 8, -8, 0, 8, 0, 8), (0, 0, 16, 16, 16, 32, 32), (A, B, B + 2, B + 4, B + 6, A, B)
        return 0, [[(mx[i] + 8 * g, my[i], (0, mt[i], 1 if g else 4, 0, int(i >= 5))) for i in range(7)]]
    if o in MIRRORS:
        t = SRC.base + SRC.mirror[MIRRORS.index(o)]
        return 0, [[(8 * i, 16 * r, (0, t + (8 if r == 1 else 0) + 2 * i, 6, 0, int(r == 2))) for r in range(3) for i in range(4)]]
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
                if rings and o in ORBS:
                    s += [(0, 0, (1, 126, 7, 0, 0)), (8, 0, (1, 126, 7, 1, 0))]
                st.append(s)
            return 2, st
        wide = {2: 2, 6: 2, 9: 3}[len(items)]
        return 0, [[(8 * (i % wide), 16 * (i // wide), k(SRC.base + it[2], it[3])) for i, it in enumerate(items)]]
    n = SRC.deco_of.get(o)
    if not n:
        return None
    count, width, xs, ys, tiles, props = SRC.deco[n]
    return 1, [[(xs[i], ys[i], k(s[tiles[i] // 2], props[i] | 8)) for i in range(count)] for s in SRC.deco_sets]


def picture(s, o):
    """[(dx, dy, pair)] -> ({(x, y): colour}, the player's palette) shaded (shades.py). Colours: 1.. of his palette, else names"""
    pic = {}
    for dx, dy, key in reversed(s):
        for y, r in enumerate(GS.pair_pixels(GBVRAM, key)):
            pic.update({(dx + x, dy + y): (v, key[2]) for x, v in enumerate(r) if v})
    if not pic:
        return {}, False
    if o in SRC.deco_of:
        return {k: shades.OWN[c] for k, c in shades.deco(pic, SRC.deco_of[o]).items()}, True
    if o in COINS:
        return shades.coin(pic), False
    if o in ORBS:
        return shades.orb(pic), False
    if o < 38 and SRC.anim_kind[o]:
        return shades.pad(pic), False
    if o in MIRRORS:
        pic = {k: (3 if v > 1 and o == MIRRORS[1] else min(v, 2), p) for k, (v, p) in pic.items()}
    return shades.portal(pic), False


def strips(pic):
    """{(x, y): colour} -> [(dx, dy, [16 x 16 lists of colours, from the top down])], as few strips as possible"""
    if not pic:
        return []
    best = None
    for ox in range(16):
        cols = {}
        for x, y in pic:
            c = cols.setdefault((x - ox) >> 4, [y, y])
            c[0], c[1] = min(c[0], y), max(c[1], y)
        n = len(cols), sum((b - a + 16) // 16 for a, b in cols.values())
        if best is None or n < best[0]:
            best = n, ox, cols
    _, ox, cols = best
    out = []
    for c, (a, b) in sorted(cols.items()):
        out.append((c * 16 + ox, a, [tuple(pic.get((c * 16 + ox + x, a + t * 16 + y), 0) for y in range(16) for x in range(16))
                                     for t in range((b - a + 16) // 16)]))
    return out


# ---------------------------------------------------------------- a level
def convert(name):
    """what a level needs, its tiles still in source colours (one_level's result is kept on disk)"""
    data = ROOT / "levels" / "level_data"
    raw = (data / (name + ".bin")).read_bytes()
    cols = [list(raw[i:i + ROWS]) for i in range(0, len(raw), ROWS)]
    novel = {int(k): v for k, v in W.json.loads((data / (name + "_novel.json")).read_text()).items()}
    objs = GS.level_object_list(name)
    end_x = (len(cols) - 10) * 16                           # (gameplay.c: the camera's last x)
    n_real = len(cols)
    while len(cols) < n_real + 3:                           # the wide screen shows more of the end wall
        cols.append(list(cols[-1]))
    bg = W.Background(name, cols, novel)
    before = [[tuple(q) for q in col] for col in bg.cells]
    W.close_sky(bg.cells, n_real - 3)
    bg.cells = [[tuple(q) for q in col] for col in bg.cells]
    none = ((("sky",), 0, 0),) * 4
    swapped = [[none, tuple(q), none] for _, _, _, q in bg.swaps]
    shades.shade_map(bg.cells, before)
    shades.shade_map(swapped, [list(c) for c in swapped])
    top = min(next(r for r in range(ROWS) if any(col[r] for col in cols)), 48)

    memo = {}

    def cell(q4):
        """4 x (frames, group, flips) -> its 256 source colours, for each of its pictures (1 or 3); None: empty"""
        q4 = tuple(q4)
        if q4 not in memo:
            n = max(1 if f[0] == "sky" else len(f) for f, _, _ in q4)
            out = []
            for k in range(n):
                a = np.zeros((16, 16), np.uint8)
                for i, (f, g, fl) in enumerate(q4):
                    if f[0] == "sky":
                        continue
                    t = np.array(f[k % len(f)], np.uint8).reshape(8, 8)
                    a[(i >> 1) * 8:(i >> 1) * 8 + 8, (i & 1) * 8:(i & 1) * 8 + 8] = np.where(t, t + {0: 0, 2: 16, 3: 32}[g], 0)[::-1 if fl & 2 else 1, ::-1 if fl & 1 else 1]
                for x, y in ALIAS.items():
                    a[a == x] = y
                out.append(a.tobytes())
            memo[q4] = tuple(out) if any(any(t) for t in out) else None
        return memo[q4]
    deep = lambda c, r: shades.ground(c, r - ROWS, False)
    cells = [[cell(col[r] if r < ROWS else deep(c, r)) for r in range(top, ROWS + DEEP)] for c, col in enumerate(bg.cells)]
    swaps = [(c, r, k, cell(s[1])) for (c, r, k, _), s in zip(bg.swaps, swapped)]

    assets = (ROOT / "src" / "assets.c").read_text()
    flags = int(re.search(r"const Level level_%s = \{(.*?)\};" % name, assets, re.S).group(1).split(",")[-1].strip() or 0)
    shown, looks = [], {}
    for x, y, o in sorted(objs, key=lambda t: t[0]):
        if o >= 128 or o == O["OBJ_LEVEL_END"]:
            continue
        if o not in looks:
            v = views(o, flags & 2)
            looks[o] = v and (v[0], [(strips(p), own) for p, own in (picture(s, o) for s in v[1])])
        if looks[o]:
            shown.append((x, y, o))
    logic = [(x, y, o) for x, y, o in sorted(objs, key=lambda t: t[0]) if o < 38 and o != O["OBJ_LEVEL_END"] or o in MIRRORS]
    song = W.level_song(name)
    beats = W.beat_list(song, W.song_hz(song)) if song else b"\xff\xff\0"
    lc = (ROOT / "src" / "level_collision.c").read_text()
    saws = int(re.search(r"\{ level_col_%s, \w+, \d+, \d+, (\d)," % name, lc).group(1))     # (bg_level_info)
    pal = colour_track(name, objs, end_x)
    print("%s: %d columns, top row %d; %d different cells; %d objects, %d touchable; colour steps %d%s" % (name, len(cols), top, len({c for col in cells for c in col}),
          len(shown), len(logic), len(pal), "; mirrored sections" if any(o in MIRRORS for _, _, o in shown) else ""))
    return dict(name=name, w=len(cols), end_x=end_x, top=top, flags=flags, saws=saws, song=song, cells=cells, map=[bytes(c) for c in cols], swaps=swaps,
                shown=shown, looks={o: v for o, v in looks.items() if v}, logic=logic, pal=pal, beats=beats, coltab=bytes(W.collision_table(novel)))


def level_kept(n):
    """(convert(n), what it says), kept in neogeo/gen until something it comes from changes"""
    h = hashlib.sha256(Path(__file__).read_text().split("\ndef level_kept(")[0].encode())
    data = ROOT / "levels" / "level_data"
    for f in sorted([f for d, p in ((ROOT / "src", "**/*.c"), (ROOT / "include", "*.h"), (ROOT / "tools", "*.py"), (ROOT / "ws/art", "*.*")) for f in d.glob(p)] +
                    [ROOT / "ws/tools" / (m + ".py") for m in ("convert", "shades", "gbc_tiles", "gbc_sprites")] + [f for f in data.glob(n + "*") if f.is_file()]):
        h.update(f.name.encode() + f.read_bytes())
    f = OUT / ("level_%s.bin" % n)
    if f.exists():
        d = f.read_bytes()
        if d[:32] == h.digest():
            return pickle.loads(d[32:])
    s = io.StringIO()
    with contextlib.redirect_stdout(s):
        r = convert(n)
    f.write_bytes(h.digest() + pickle.dumps((r, s.getvalue())))
    return r, s.getvalue()


# ---------------------------------------------------------------- tiles
class Tiles:
    """the sprite ROM's 16 x 16 tiles"""
    def __init__(self):
        self.no, self.all = {}, []
        self.add(bytes(256))

    def add(self, px):
        """a tile of 256 colours 0..15 -> (number, flips 1 across, 2 upside down)"""
        px = bytes(px)
        if px in self.no:
            return self.no[px]
        n = len(self.all)
        self.all.append(px)
        a = np.frombuffer(px, np.uint8).reshape(16, 16)
        for f, b in ((3, a[::-1, ::-1]), (2, a[::-1]), (1, a[:, ::-1]), (0, a)):
            self.no[b.tobytes()] = n, f
        return n, 0

    def run(self, frames):
        """several, one after the other (never shared with turned ones) -> the first's number"""
        k = ("run",) + tuple(frames)
        if k not in self.no:
            self.no[k] = len(self.all)
            self.all += [bytes(f) for f in frames]
        return self.no[k]

    def rom(self):
        """bit planes: per 8 x 8 quarter (right top, right bottom, left top, left bottom) 8 rows of 4 planes, leftmost pixel lowest"""
        a = np.frombuffer(b"".join(self.all), np.uint8).reshape(-1, 16, 16)
        q = np.stack([a[:, :8, 8:], a[:, 8:, 8:], a[:, :8, :8], a[:, 8:, :8]], 1)        # tile, quarter, row, x
        planes = [np.packbits(q >> p & 1, axis=3, bitorder="little")[..., 0] for p in range(4)]
        return np.stack(planes, 3).tobytes()                    # plane 0, 1 (C1), 2, 3 (C2)


def pack(sets, most=15):
    """sets of colours -> the fewest palettes that hold them all, each a list; big ones first, where they add least"""
    pals = []
    for s in sorted({frozenset(s) for s in sets}, key=lambda s: (-len(s), sorted(map(str, s)))):
        ok = [p for p in pals if len(p | s) <= most]
        if ok:
            p = min(ok, key=lambda p: (len(s - p), len(p)))
            p |= s
        else:
            assert len(s) <= most, s
            pals.append(set(s))
    return [sorted(p, key=str) for p in pals]


def quarters(d):
    """32 bytes of the WonderSwan's tiles each -> 64 pixels"""
    out = []
    for i in range(0, len(d), 32):
        out.append([sum((d[i + y * 4 + p] >> 7 - x & 1) << p for p in range(4)) for y in range(8) for x in range(8)])
    return out


def small(px):
    """an 8 x 8 picture in the top left corner of a tile"""
    return [px[y * 8 + x] if x < 8 and y < 8 else 0 for y in range(16) for x in range(16)]


def main():
    text = (ROOT / "src" / "assets.c").read_text()
    order = re.findall(r"&level_(\w+)", text.split("game_levels[] = {")[1].split("};")[0])
    names = [n for n in order if not re.fullmatch(r"test\d*", n)]
    names = [n for n in names if not sys.argv[1:] or n in sys.argv[1:]]
    OUT.mkdir(parents=True, exist_ok=True)
    levels = []
    with ProcessPoolExecutor(5) as ex:
        for r, s in ex.map(level_kept, names):
            print(s, end="", flush=True)
            levels.append(r)
    T, S, H = Tiles(), [], []
    # ------------ the player's pictures: 256 ids, and for upside down (colours 1..3 of his palette)
    q = quarters(W.player_images())
    images = []
    for i in range(0, len(q), 4):
        a = np.zeros((16, 16), np.uint8)
        for k in range(4):
            a[(k & 1) * 8:(k & 1) * 8 + 8, (k >> 1) * 8:(k >> 1) * 8 + 8] = np.array(q[i + k]).reshape(8, 8)
        images.append(T.add(a.tobytes()))
    word = lambda t, pal, spin=0: (t[0] & 0xFFFF) << 16 | pal << 8 | (t[0] >> 16) << 4 | spin << 2 | t[1]
    # palettes: 1 the player's and what has his colours, 2 the background's squares, then the objects', then the levels'
    OWN, SKY = 1, 2
    S.append(".globl ng_player\nng_player:\n" + longs([word(t, OWN) for t in images]))
    fixed = [T.add(small(px)) for px in quarters(b"".join(W.FIXED))]
    S.append(".globl ng_fixed\nng_fixed:\n" + longs([word(t, OWN) for t in fixed]))
    # ------------ the background: 16 x 16 tiles, column by column, and mirrored
    sq = shades.pixels("gda_squares.png")
    assert sq.shape == (256, 256)
    out = []
    for a in (sq, sq[:, ::-1]):
        a = np.where(a == 2, 2, np.where(a == 3, 1, 0)).astype(np.uint8)       # 1: convert.PAL's P1, 2: P2 (convert.py sky_tiles)
        out += [word(T.add(a[y:y + 16, x:x + 16].tobytes()), SKY) for x in range(0, 256, 16) for y in range(0, 256, 16)]
    S.append(".globl ng_sky\nng_sky:\n" + longs(out))
    # ------------ the objects' palettes
    looks = {}
    for L in levels:
        for o, v in L["looks"].items():
            looks[L["flags"] & 2, o] = v
    used = [set(t) - {0} for v in looks.values() for st, own in v[1] if not own for _, _, ts in st for t in ts]
    obj_pal = pack(used)
    first_obj = 3
    colour = lambda n: 0 if n == "black" else 0x7FFF if n == shades.WHITE else to15(shades.HUES[n[0]][n[1]])
    S.append(".globl ng_obj_pal\nng_obj_pal:\n" + words([c for p in obj_pal for c in ([0] + [colour(n) for n in p] + [0] * 15)[:16]]))
    # ------------ the levels' palettes
    first_map = first_obj + len(obj_pal)
    sets = [set(b"".join(c)) - {0} for L in levels for c in {c for col in L["cells"] for c in col if c} | {s[3] for s in L["swaps"] if s[3]}]
    map_pal = pack(sets)
    S.append(".globl ng_map_pal\nng_map_pal:\n" + bytes_([v for p in map_pal for v in ([0] + p + [0] * 15)[:16]]))
    colour_sets = [set(p) for p in map_pal]
    seen = {None: 0}

    def cell_word(c):
        if c not in seen:
            s = set(b"".join(c)) - {0}
            k = next(i for i, p in enumerate(colour_sets) if s <= p)
            at = bytes([0 if v not in s else map_pal[k].index(v) + 1 for v in range(256)])
            f = [t.translate(at) for t in c]
            seen[c] = word((T.run(f), 0), first_map + k, 1) if len(f) > 1 else word(T.add(f[0]), first_map + k)
        return seen[c]
    # ------------ the objects' strips
    items, defs, item_at, def_at = [], [], {}, {}

    def item(st, own):
        d = []
        for dx, dy, ts in st:
            if own:
                k, at = OWN, None
            else:
                s = {c for t in ts for c in t if c}
                k = next((i for i, p in enumerate(obj_pal) if s <= set(p)), None)
            w = []
            for t in ts:
                if own:
                    w.append(word(T.add(t), OWN))
                else:
                    i = k if k is not None else next(i for i, p in enumerate(obj_pal) if set(t) - {0} <= set(p))
                    w.append(word(T.add([obj_pal[i].index(c) + 1 if c else 0 for c in t]), first_obj + i))
            d.append((dx, dy, w))
        key = repr(d)
        if key not in item_at:
            item_at[key] = "item_%d" % len(item_at)
            items.append("%s: .word %d\n" % (item_at[key], len(d)) + "".join("\t.byte %d, %d\n\t.word %d\n" % (dx, dy, len(w)) + longs(w) for dx, dy, w in d))
        return item_at[key]
    for key, (kind, st) in looks.items():
        p = [item(s, own) for s, own in st]
        if len(set(p)) == 1:
            kind, p = 0, p[:1]
        def_at[key] = kind, "look_%d" % len(def_at)
        defs.append("%s: .long %s\n" % (def_at[key][1], ", ".join(p)))
    # ------------ the levels
    songs = list(dict.fromkeys(L["song"] for L in levels if L["song"]))
    table, cols, col_no, cell_ids, cell_list = [], [], {}, {}, []

    def cell_id(c):
        w = cell_word(c)
        if w not in cell_ids:
            cell_ids[w] = len(cell_list)
            cell_list.append(w)
        return cell_ids[w]
    cell_id(None)

    def column(text_):
        if text_ not in col_no:
            col_no[text_] = "col_%d" % len(col_no)
            cols.append("%s:\n%s" % (col_no[text_], text_))
        return col_no[text_]
    for n, L in enumerate(levels):
        P = "l%d_" % n
        S.append(P + "vcol: .long " + ", ".join(column(words([cell_id(c) for c in col])) for col in L["cells"]) + "\n")
        S.append(P + "mcol: .long " + ", ".join(column(bytes_(c[L["top"]:])) for c in L["map"]) + "\n")
        S.append(P + "logic:\n" + "".join("\t.word %d, %d\n\t.byte %d, 0\n" % t for t in L["logic"]) + "\t.word 0xffff, 0xffff, 0xffff\n")
        b = L["beats"]
        S.append(P + "beats: .word " + ", ".join("%d, %d" % (b[i] | b[i + 1] << 8, b[i + 2]) for i in range(0, len(b), 3)) + "\n")
        S.append(P + "coltab:\n" + bytes_(L["coltab"]))
        S.append(P + "swaps:\n" + "".join("\t.word %d\n\t.byte %d, %d\n" % (c, r, k) + longs([cell_word(L["cells"][c][r - L["top"]]), cell_word(v)]) for c, r, k, v in L["swaps"])
                 + "\t.word 0x7000, 0, 0, 0, 0, 0\n")
        spin = [(c, r, cell_word(v)) for c, col in enumerate(L["cells"]) for r, v in enumerate(col, L["top"]) if v and len(v) > 1]
        S.append(P + "spins:\n" + "".join("\t.word %d, %d\n\t.long %d\n" % t for t in spin) + "\t.word 0x7000, 0, 0, 0\n")
        for part, deco in (("obj", False), ("deco", True)):
            S.append(P + part + ":\n" + "".join("\t.word %d, %d\n\t.long %s\n\t.word %d\n" % (x, y, def_at[L["flags"] & 2, o][1], def_at[L["flags"] & 2, o][0])
                                                for x, y, o in L["shown"] if (o in SRC.deco_of) == deco) + "\t.word 0x7000, 0, 0, 0, 0\n")
        grounds = list(dict.fromkeys(g for _, _, g in L["pal"]))
        S.append(P + "ground:\n" + "".join(words(g) for g in grounds))
        S.append(P + "pal:\n" + "".join("\t.word %d\n" % x + words(p) + "\t.long %sground+%d\n" % (P, 32 * grounds.index(g)) for x, p, g in L["pal"]) + "\t.word 0xffff\n")
        table.append("\t.long " + ", ".join(P + k for k in ("vcol", "mcol", "logic", "beats", "coltab", "swaps", "spins", "obj", "deco", "pal")) +
                     "\n\t.word %d, %d, %d, %d\n\t.byte %d, %d, %d, %d\n" % (L["w"], L["end_x"], len(L["logic"]), len(L["swaps"]), L["top"],
                                                                            songs.index(L["song"]) + 1 if L["song"] else 0, L["flags"], L["saws"]))
    assert len(cell_list) < 65536
    S.append(".globl ng_cells\nng_cells:\n" + longs(cell_list))
    S.append(".globl ng_levels\nng_levels:\n" + "".join(table))
    own = [to15(tuple(int(v * 255 / 31 + .5) for v in rgb15(W.sprite_colours()[s]))) if s else 0 for s in W.SPR] + [0, 0]
    S.append(".globl ng_own_pal\nng_own_pal:\n" + words(own[:16]))
    # ------------ the end wall's particles: 128 steps of 16: how far from the wall, y, picture (0: none)
    v = re.search(r"end_particle_steps\[[^=]*=\s*\{(.*)\};", (ROOT / "src" / "graphics" / "end_particles.c").read_text(), re.S)[1]
    v = [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", re.sub(r"//[^\n]*|/\*.*?\*/", "", v))]
    pairs = []
    for k in range(14):
        px = np.zeros((16, 16), np.uint8)
        px[:, :8] = np.array([W.spr_index(7, c) for r in GS.pair_pixels(GBVRAM, (0, 36 + 2 * k, 7, 0, 0)) for c in r]).reshape(16, 8)
        pairs.append(px)
    ends = []
    for i in range(0, len(v), 4):
        fl, px = v[i + 3] >> 5 & 3, pairs[(v[i + 2] - 36) >> 1].copy()
        if fl & 1:
            px[:, :8] = px[:, :8][:, ::-1]
        if fl & 2:
            px = px[::-1]
        ends.append("\t.word %d, %d\n\t.long %d\n" % (v[i + 1], v[i], word(T.add(px.tobytes()), OWN) if px.any() else 0))
    S.append(".globl ng_ends\nng_ends:\n" + "".join(ends))
    S.append(".globl ng_glow\nng_glow:\n" + longs([word(T.add(pairs[k].tobytes()), OWN) for k in range(3)]))
    head = "/* Generated by neogeo/tools/convert.py - do not edit */\n"
    (OUT / "data.s").write_text(head + "\t.section .rodata\n\t.balign 4\n" + "\t.balign 2\n".join(S + defs + items), newline="\n")
    # (the columns: in the second program ROM; ngdevkit's link script puts files with this name there)
    (OUT / "cols__bank.s").write_text(head + "\t.section .rodata\n" + "".join("\t.balign 2\n\t.globl %s\n%s" % (c[:c.index(":")], c) for c in cols), newline="\n")
    assert all(16 * L["w"] < 32000 for L in levels)
    (OUT / "data.h").write_text(head + "#define LEVELS %d\n#define PAL_OBJ %d\n#define OBJ_PALS %d\n#define PAL_MAP %d\n#define MAP_PALS %d\n"
                                % (len(levels), first_obj, len(obj_pal), first_map, len(map_pal)), newline="\n")
    (OUT / "levels.txt").write_text("\n".join(names) + "\n")
    (OUT / "songs.txt").write_text("\n".join(songs) + "\n")
    (OUT / "tiles.bin").write_bytes(T.rom())
    print("%d levels: %d tiles (%d KB), %d cells, palettes: %d for objects, %d for levels" % (len(levels), len(T.all), len(T.all) >> 3, len(cell_list), len(obj_pal), len(map_pal)))


def lines(kind, v, n=16):
    v = list(v)
    return "".join("\t.%s %s\n" % (kind, ",".join(map(str, v[i:i + n]))) for i in range(0, len(v), n))


longs = lambda v: lines("long", v)
words = lambda v: lines("word", v)
bytes_ = lambda v: lines("byte", v)

if __name__ == "__main__":
    main()
