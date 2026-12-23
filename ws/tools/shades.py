"""More shades than the Game Boy Color's 3 a palette, after Geometry Dash Advance (MIT licence, ws/art/GDA-LICENSE.txt; its orb and
chain are in ws/art), as in the PC Engine version: portals, orbs, pads, coins, decorations and the ground.

A picture here: {(x, y): (colour 1..3, Game Boy palette)}; shaded ones have a name (NAMES) in place of the colour."""
import functools
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image

ART = Path(__file__).resolve().parents[1] / "art"
WHITE = "white"
HUES = {"green": ((88, 255, 96), (0, 248, 56), (0, 200, 0)), "cyan": ((112, 248, 248), (56, 208, 248), (0, 176, 248)),
        "yellow": ((248, 248, 152), (248, 240, 72), (248, 200, 40)), "orange": ((248, 216, 80), (248, 168, 0), (248, 96, 0)),
        "pink": ((248, 160, 248), (248, 112, 248), (248, 32, 248)), "red": ((248, 136, 112), (248, 72, 40), (248, 0, 0)),
        "turquoise": ((0, 248, 248), (0, 224, 208), (0, 200, 176)), "gold": ((255, 160, 40), (225, 120, 10), (180, 80, 0)),
        "blue": ((215, 235, 255), (180, 215, 255), (130, 170, 230))}
# Game Boy palette -> hues of its colours 2 and 3 (1 is black; palette 0 the player's)
OF = {1: ("green", WHITE), 2: ("cyan", "cyan"), 3: ("gold", "yellow"), 4: ("pink", "pink"), 5: ("red", "red"),
      6: ("orange", "turquoise"), 7: ("blue", WHITE)}
# the objects' own three palettes: sprite palettes 3..5
SETS = [("green", "cyan", "pink", "red"), ("gold", "yellow", "orange", "turquoise"), ("blue",)]
FIRST = 3
PAL = [["", "black", WHITE] + [(h, k) for h in s for k in range(3)] for s in SETS]
# the player's palette: his colours (1, 2), black, and shades of his colours (start.c look_take)
MID_2, HALF_2, MID_1, LIGHT_2 = "mid 2", "half 2", "mid 1", "light 2"
OWN = {1: 1, 2: 2, 3: 3, MID_2: 6, HALF_2: 7, MID_1: 8, LIGHT_2: 9}


def colours():
    """the three palettes, 0RGB"""
    q = lambda c: (c[0] + 8) // 17 << 8 | (c[1] + 8) // 17 << 4 | (c[2] + 8) // 17
    out = []
    for p in PAL:
        v = [0 if n in ("", "black") else 0xFFF if n == WHITE else q(HUES[n[0]][n[1]]) for n in p]
        out += v + [0] * (16 - len(v))
    return out


def near(x, y):
    return (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)


def name(v, p, k=1):
    """colour v of Game Boy palette p, k: 0 light, 1 as it is, 2 dark"""
    if v == 1:
        return "black"
    h = OF[p][v - 2]
    return h if h == WHITE else (h, k)


def pieces(pic, limit=99):
    """how many 8 x 8 sprites it takes at least, and where their grid starts"""
    best = None
    for oy in range(8):
        for ox in range(8):
            n = len({((x - ox) >> 3, (y - oy) >> 3) for x, y in pic})
            if best is None or n < best[0]:
                best = n, ox, oy
    return best


def portal(pic):
    """light above, dark below, a white line around the outside where that takes no more sprites"""
    main = {k: v for k, v in pic.items() if v[0] in (2, 3)}
    xs, ys = [x for x, _ in pic], [y for _, y in pic]
    x0, x1, y0, y1 = min(xs) - 1, max(xs) + 1, min(ys) - 1, max(ys) + 1
    todo, outside = [(x0, y0)], set()
    while todo:                                         # what is around it, not what is seen through it
        k = todo.pop()
        if k not in outside and k not in main and x0 <= k[0] <= x1 and y0 <= k[1] <= y1:
            outside.add(k)
            todo += near(*k)
    big = [y for _, y in main]
    top, high = min(big), max(big) - min(big) + 1
    out = {k: name(*v) for k, v in pic.items()}
    for (x, y), (v, p) in main.items():
        d = (y - top) * 3 / high
        out[x, y] = name(v, p, 0 if d < .9 else 2 if d >= 2.1 else 1)
    line = {k for k in outside if any(n in main for n in near(*k))}
    most = max(pieces(pic)[0], len({(x >> 3, y >> 3) for x, y in pic}))
    for cut in (lambda k: True, lambda k: x0 < k[0] < x1, lambda k: y0 < k[1] < y1, lambda k: x0 < k[0] < x1 and y0 < k[1] < y1):
        more = {k for k in line if cut(k)}
        if pieces(set(pic) | more)[0] <= most:
            break
    else:
        more = line & set(pic)
    out.update({k: WHITE for k in more})
    return out


def art(n):
    im = Image.open(ART / (n + ".png")).convert("L")
    return {(x, y): im.getpixel((x, y)) for y in range(im.height) for x in range(im.width) if im.getpixel((x, y))}


def orb(pic):
    """the glowing ball in its white ring (the sparks stay)"""
    main = [v for v in pic.values() if v[0] > 1 and v[1] != 7]
    v, p = max(main, key=main.count)
    out = {k: name(*c) for k, c in pic.items()}
    out = {k: WHITE if c[0] == "blue" else c for k, c in out.items()}
    for (x, y), c in art("gda_orb").items():
        if 2 <= x < 14 and 2 <= y < 14:                 # (the ring around it is the level's)
            out[x, y] = {255: WHITE, 85: name(v, p), 170: name(v, p, 0)}[c]
    return out


def pad(pic):
    """the middle glows"""
    return {(x, y): name(v, p, 0 if 4 <= x < 12 and all((n, y) in pic for n in range(4, 12)) else 1) for (x, y), (v, p) in pic.items()}


def coin(pic):
    """light from above on the left"""
    return {(x, y): name(v, p, 0 if x + y < 11 else 2 if x + y > 19 else 1) for (x, y), (v, p) in pic.items()}


def deco(pic, n):
    ys = [y for _, y in pic]
    if "chain" in n:                                    # Geometry Dash Advance's, fading towards its far end
        up = n.endswith("up")
        return {(x, min(ys) + 31 - y if up else max(ys) - 31 + y): 2 if c > 200 else MID_2 if c > 120 else HALF_2
                for (x, y), c in art("gda_chain").items()}
    out = {k: v for k, (v, _) in pic.items()}
    if "spike" in n or "cloud" in n:                    # darker towards the foot
        for x, y in pic:
            d = y - min(ys) if n[-1] in "24" else max(ys) - y
            if out[x, y] == 2 and d < 6:
                out[x, y] = HALF_2 if d < 3 else MID_2
        return out
    for (x, y), (v, _) in pic.items():
        if v == 1 and (x, y + 1) not in pic:            # the shapes: a darker lower edge
            out[x, y] = MID_1
        elif v == 2 and all(pic.get(k, (0,))[0] == 2 for k in near(x, y)):
            out[x, y] = LIGHT_2                         # the balls glow
    return out


def cut(pic, own):
    """-> [(dx, dy, 64 pixels, sprite palette)]"""
    if not pic:
        return []
    if own:
        pal, at = 0, OWN
    else:
        used = set(pic.values())
        n = next(i for i, p in enumerate(PAL) if used <= set(p))
        pal, at = FIRST + n, {c: i for i, c in enumerate(PAL[n])}
    _, ox, oy = pieces(pic)
    cells = {}
    for (x, y), c in pic.items():
        gx, gy = (x - ox) >> 3, (y - oy) >> 3
        cells.setdefault((gy, gx), [0] * 64)[(y - oy & 7) * 8 + (x - ox & 7)] = at[c]
    return [(gx * 8 + ox, gy * 8 + oy, tuple(px), pal) for (gy, gx), px in sorted(cells.items())]


# ---------------------------------------------------------------- the ground, a palette of its own: 1 white, then how deep below the line
GROUND_PAL = 2


def pixels(name):
    im = Image.open(ART / name)
    return np.frombuffer(im.tobytes(), np.uint8).reshape(im.height, im.width)


def tiles8(a):
    """the 8 x 8 tiles of a picture, row by row"""
    return [tuple(map(int, a[y:y + 8, x:x + 8].reshape(64))) for y in range(0, a.shape[0], 8) for x in range(0, a.shape[1], 8)]


@functools.lru_cache(None)
def ground_cells():
    """GDA's ground: a square of 64 x 64 that gets darker downwards. [row][column] of 4 x 4 cells, each 4 tiles;
    a fifth row for all that is deeper"""
    a = pixels("gda_ground.png")
    t = tiles8(np.concatenate([a, np.repeat(a[56:57], 16, 0)]))
    return [[tuple(t[(r * 2 + k) * 8 + c * 2 + i] for k in (0, 1) for i in (0, 1)) for c in range(4)] for r in range(5)]


def ground(c, r, over):
    """a cell of the ground, r cells below its top; over: hanging from above, upside down. -> 4 x (frames, group, flips)"""
    t = ground_cells()[min(r, 4)][c & 3]
    return [((t[i ^ 2] if over else t[i],), GROUND_PAL, 2 if over else 0) for i in range(4)]


def ground_colours(g, small, darker):
    """16 words from the ground's colour (5 bits a channel), small: -> 0RGB: ever darker, black, the line (GDA's src/color.c)"""
    face = []
    for k in range(6):
        w = small(sum(int((g >> s & 31) * (1 - k * 5 / 31) + .5) << s for s in (0, 5, 10)))
        face.append(darker(face[-1], face[-1], .8, w) if k else w)      # (they stay different)
    return (0, *face, 0, 0xFFF, *[0] * 7)


def squares():
    """GDA's background: (its different tiles, 32 x 32 map words without the first tile's place: tile, flips << 14), mirrored too"""
    a, out, at, maps = pixels("gda_squares.png"), [], {}, []
    for rev in (False, True):
        m = []
        for t in tiles8(a[:, ::-1] if rev else a):
            q = np.array(t, np.uint8).reshape(8, 8)
            for fl in range(4):
                k = tuple(map(int, FLIP[fl](q).reshape(64)))
                if k in at:
                    break
            else:
                fl, k = 0, t
                at[t] = len(out)
                out.append(t)
            m.append(at[k] | fl << 14)
        maps.append(m)
    return out, maps


# ---------------------------------------------------------------- the map: blocks, spikes, thorns, saws, bushes. Palette MAP_PAL:
# 1..5 the sky's colour ever darker, 6 black, 7 and 8 between the sky and the outline, 9 the outline, 10..12 the player's first colour and two darker
# ones, 13 and 14 the second and a darker one, 15 the sky
MAP_PAL = 3
STEPS = [13 / 16, 11 / 16, 8 / 16, 6 / 16, 3 / 16]      # (start.c map_colours; GDA: 1 - k * 5 / 31)
FROM_GDA = np.array([0, 15, 1, 2, 3, 4, 5, 6, 7, 7, 8, 9, 15, 4, 5, 6], np.uint8)
D, K, O, A, W, A2, M, Q, S = 1, 2, 3, 5, 8, 11, 12, 13, 15      # convert.PAL
PLAIN = np.full(16, 255, np.uint8)                      # convert.PAL -> here; 255: not in this palette
PLAIN[[0, D, K, O, A, W, A2, Q, S]] = 0, 2, 6, 9, 10, 9, 13, 5, 15
LIGHT = np.array([1, *STEPS, 0] + [9] * 8 + [1])        # how light, 9: no shade of the sky's
FLIP = (lambda a: a, lambda a: a[:, ::-1], lambda a: a[::-1], lambda a: a[::-1, ::-1])


def look(cell, f=0):
    """a cell's 16 x 16 pixels, as convert.PAL; the ground's empty"""
    a = np.zeros((16, 16), np.uint8)
    for i, (frames, g, fl) in enumerate(cell):
        if frames[0] != "sky" and not g:
            a[(i >> 1) * 8:(i >> 1) * 8 + 8, (i & 1) * 8:(i & 1) * 8 + 8] = FLIP[fl](np.array(frames[f % len(frames)], np.uint8).reshape(8, 8))
    return a


def near1(m):
    b = np.pad(m, 1)
    return b[1:-1, 1:-1] | b[:-2, 1:-1] | b[2:, 1:-1] | b[1:-1, :-2] | b[1:-1, 2:]


def alike(a, b):
    """how well GDA's piece b fits our picture a, 0: not. The player's colours are ours alone (bushes: sprites in GDA)"""
    if (b >> 4)[b & 15 > 0].any():
        return 0
    b = b & 15
    deco = (a == A) | (a == A2)
    mine, its = (a > 0) & ~deco, (b > 0) & ~deco
    if not mine.any() or not its.any():
        return 0
    same = (mine & its).sum() / (mine | its).sum()
    if same < (.6 if deco.any() else .75):
        return 0
    for ax in (0, 1):                                   # as high and as wide
        p, q = np.flatnonzero(mine.any(ax)), np.flatnonzero(its.any(ax))
        if abs(p[0] - q[0]) > 1 or abs(p[-1] - q[-1]) > 1:
            return 0
    la, lb = (a == O) | (a == W), ((b == 11) | (b == 10)) & ~deco
    n = la.sum() + lb.sum()
    line = ((la & near1(lb)).sum() + (lb & near1(la)).sum()) / n if n else 1
    return same + line if line > .85 else 0


@functools.lru_cache(None)
def gda_pieces():
    d = (ART / "gda_pieces.bin").read_bytes()
    out = {}
    for i in range(0, len(d), 144):
        v = np.frombuffer(d[i + 16:i + 144], np.uint8)
        out[d[i:i + 16]] = FROM_GDA[np.stack([v & 15, v >> 4], 1).reshape(16, 16)]
    return out


def smooth(a):
    """dots of two shades in turn become the shade between them"""
    v = LIGHT[np.minimum(a, 15)]
    ok = (v < 8) & (a > 0) & (a < 16)
    l, r = np.roll(v, 1, 1), np.roll(v, -1, 1)
    lo, ro = np.roll(ok, 1, 1), np.roll(ok, -1, 1)
    dots = ok & lo & ro & (l == r) & (l != v)
    m = (v * 2 + l + r) / 4
    want = np.abs(m[..., None] - LIGHT[None, None, :7]).argmin(-1)
    return np.where(dots, np.where(want == 0, 15, want), a).astype(np.uint8)


def blobs(m):
    """the connected parts of a mask, as lists of (y, x)"""
    left, out = set(zip(*map(np.ndarray.tolist, np.nonzero(m)))), []
    while left:
        todo, one = [left.pop()], []
        while todo:
            y, x = todo.pop()
            one.append((y, x))
            for k in ((y + a, x + b) for a in (-1, 0, 1) for b in (-1, 0, 1)):
                if k in left:
                    left.remove(k)
                    todo.append(k)
        out.append(one)
    return out


def circle(one):
    """(y, x, radius) of a saw's or half a saw's pixels, None: not round"""
    p = np.array(one)
    (t, l), (b, r) = p.min(0), p.max(0) + 1
    h, w = b - t, r - l
    cy, cx = (t + b) / 2, (l + r) / 2
    if max(h, w) < 12:
        return None
    if abs(h - w) > 3:
        if abs(2 * h - w) <= 4:                         # half of one
            cy = b if (p[:, 0] >= b - 3).sum() > (p[:, 0] < t + 3).sum() else t
        elif abs(2 * w - h) <= 4:
            cx = r if (p[:, 1] >= r - 3).sum() > (p[:, 1] < l + 3).sum() else l
        else:
            return None
    return cy, cx, max(h, w) / 2, (int(t), int(b), int(l), int(r))


def round_shade(cells):
    """turning saws and wheels: {(column, row, quarter): (dark, bright)}, each (y, x of the middle from the quarter's corner, radius) or None;
    and the dark ones: (y, x, radius, (top, bottom, left, right)) in the level"""
    turn, dark = {}, []
    for c, col in enumerate(cells):
        for r, q in enumerate(col):
            for i, (frames, g, fl) in enumerate(q):
                if len(frames) > 1:
                    turn[r * 2 + (i >> 1), c * 2 + (i & 1)] = FLIP[fl](np.array(frames[0]).reshape(8, 8))
    out, memo = {}, {}
    for one in blobs_of(turn):
        y0, x0 = min(y for y, _ in one), min(x for _, x in one)
        a = np.zeros(((max(y for y, _ in one) - y0 + 1) * 8, (max(x for _, x in one) - x0 + 1) * 8), np.uint8)
        for y, x in one:
            a[(y - y0) * 8:(y - y0) * 8 + 8, (x - x0) * 8:(x - x0) * 8 + 8] = turn[y, x]
        k = a.shape, a.tobytes()
        if k not in memo:
            memo[k] = [[v for v in map(circle, blobs(m)) if v] for m in (a == K, (a == A) | (a == A2))]
        dark += [(cy + y0 * 8, cx + x0 * 8, rad, (t + y0 * 8, b + y0 * 8, l + x0 * 8, r_ + x0 * 8)) for cy, cx, rad, (t, b, l, r_) in memo[k][0]]
        for y, x in one:
            v = []
            for all_ in memo[k]:
                at = [(np.hypot(cy - (y - y0) * 8 - 4, cx - (x - x0) * 8 - 4) - rad, cy - (y - y0) * 8, cx - (x - x0) * 8, rad) for cy, cx, rad, _ in all_]
                v.append(min(at)[1:] if at and min(at)[0] < 6 else None)
            out[x >> 1, y >> 1, (y & 1) << 1 | x & 1] = tuple(v)
    return out, dark


def blobs_of(turn):
    if not turn:
        return []
    m = np.zeros((max(y for y, _ in turn) + 1, max(x for _, x in turn) + 1), bool)
    m[tuple(np.array(list(turn)).T)] = True
    return blobs(m)


def shade_map(cells, before):
    """The map's cells [column][row] with more shades; before: as they were before convert.py close_sky. -> how many cells got GDA's"""
    if not cells:
        return 0
    P, (saws, discs), n = gda_pieces(), round_shade(cells), 0
    h, w = len(cells[0]) * 16, len(cells) * 16
    img = np.zeros((h, w), np.uint8)
    memo = {}
    for c, col in enumerate(cells):
        for r, q in enumerate(col):
            if all(f[0][0] == "sky" or f[1] for f in q):
                continue
            k = (before[c][r], q)
            if k not in memo:
                a, b = look(q), P.get(hashlib.md5(look(before[c][r]).tobytes()).digest())
                mine = PLAIN[a]
                if b is not None:
                    deco = (a == A) | (a == A2)
                    mine = np.where(deco | (b == 0), mine, b) if deco.any() else b
                    if not deco.any():
                        mine = np.where((b == 0) & (a == S), 15, b)
                memo[k] = mine, b is not None
            img[r * 16:r * 16 + 16, c * 16:c * 16 + 16] = memo[k][0]
            n += memo[k][1]
    img = smooth(img)
    disc = np.zeros((h, w), bool)                       # inside a saw nothing shows through
    for cy, cx, rad, (t, b, l, r_) in discs:
        yy, xx = np.mgrid[t:b, l:r_]
        disc[t:b, l:r_] |= np.hypot(yy + .5 - cy, xx + .5 - cx) < .72 * rad
    img[disc & (img == 0)] = 15
    # the player's colours: bushes darker towards the foot, the rest at its lower edge
    for own, darks in ((10, (11, 12)), (13, (14, 14))):
        m = img == own
        if not m.any():
            continue
        foot = np.zeros((h, w), np.uint8)
        for up in (False, True):
            z = img[::-1] if up else img
            own_, dark = z == own, (z == 6) | (z == 5)
            gap = ~own_ & np.vstack([np.zeros((1, w), bool), own_[:-1]]) & np.vstack([own_[1:] | dark[1:], np.zeros((1, w), bool)])      # a dot in the bush
            solid = dark & np.vstack([dark[1:], np.ones((1, w), bool)])         # (single dots are part of the bush)
            left, f = np.zeros(w, int), np.zeros((h, w), np.uint8)
            for y in range(h - 1, -1, -1):              # rows above what it grows on
                left = np.where(solid[y], 1, np.where((own_[y] | dark[y] | gap[y]) & (left > 0) & (left < 7), left + 1, 0))
                f[y] = np.where(own_[y] & (left > 1), left - 1, 0)
            # as its neighbours, so that the shade's edge is even
            f = np.where(f > 0, np.maximum(f, np.maximum(np.where(np.roll(f, 1, 1) > 0, np.roll(f, 1, 1) - 1, 0), np.where(np.roll(f, -1, 1) > 0, np.roll(f, -1, 1) - 1, 0))), 0)
            f = f[::-1] if up else f
            foot = np.where(foot == 0, f, foot)
        long_ = m & np.roll(m, 1, 0) & np.roll(m, -1, 0) & np.roll(m, 2, 0) & np.roll(m, -2, 0)
        tall = np.zeros_like(m)
        for k in range(-6, 7):
            tall |= np.roll(long_, k, 0)
        grow = (foot > 0) & tall
        low = m & ~np.roll(m, -1, 0) & (np.roll(img, -1, 0) == 0)
        img[grow & (foot > 3)] = darks[0]
        img[grow & (foot <= 3)] = darks[1]
        img[low & ~grow] = darks[0]
    ring = lambda y, x, cy, cx, rad: np.hypot(y + .5 - cy, x + .5 - cx) / rad
    yy, xx = np.mgrid[0:8, 0:8]
    done = {}
    for c, col in enumerate(cells):
        for r, q in enumerate(col):
            new = list(q)
            for i, (frames, g, fl) in enumerate(q):
                y, x = r * 16 + (i >> 1) * 8, c * 16 + (i & 1) * 8
                hub = disc[y:y + 8, x:x + 8]
                if g or frames[0] == "sky" and not hub.any():
                    continue
                if len(frames) == 1:
                    t = img[y:y + 8, x:x + 8]
                    if t.max() < 16:
                        new[i] = ((tuple(map(int, t.reshape(64))),), MAP_PAL, 0)
                    continue
                k = (frames, fl, saws.get((c, r, i)), hub.tobytes())
                if k not in done:
                    out = []
                    for f in frames:
                        t = PLAIN[FLIP[fl](np.array(f, np.uint8).reshape(8, 8))]
                        t = np.where(hub & (t == 0), 15, t)
                        if k[2] and k[2][0]:
                            d = ring(yy, xx, *k[2][0])
                            t = np.where((t == 6) & (d < .72), np.where(d < .3, 3, np.where(d < .52, 4, 5)), t)
                        if k[2] and k[2][1]:
                            t = np.where((t == 10) & (ring(yy, xx, *k[2][1]) < .6), 11, t)
                        out.append(t)
                    done[k] = None if max(t.max() for t in out) > 15 else (tuple(tuple(map(int, t.reshape(64))) for t in out), MAP_PAL, 0)
                if done[k]:
                    new[i] = done[k]
            col[r] = tuple(new)
    return n
