"""More shades than the Game Boy Color's 3 a palette, after Geometry Dash Advance (MIT licence, ws/art/GDA-LICENSE.txt; its orb and
chain are in ws/art), as in the PC Engine version: portals, orbs, pads, coins, decorations and the ground.

A picture here: {(x, y): (colour 1..3, Game Boy palette)}; shaded ones have a name (NAMES) in place of the colour."""
from pathlib import Path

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
FACE, LINE, EDGE = (1, .93, .86, .79, .72, .65), (1, .89, .78, .67), (1, .89, .78, .67)


def ground(px, y0, flat=False):
    """a tile of the Game Boy's ground (0 the line, 1 the squares, 2 and 3 their edges), its first row y0 below the ground's top"""
    out = []
    for i, v in enumerate(px):
        d = 0 if flat else max(0, y0 + (i >> 3) - 1)
        out.append(1 if v == 0 else 2 + min(5, d * 6 // 15) if v == 1 else (8 if v == 2 else 12) + min(3, d * 4 // 15))
    return tuple(out)


def ground_colours(g, l, e, small, darker):
    """16 words from the ground's three colours (5 bits a channel), small: -> 0RGB"""
    part = lambda c, f: small(sum(int((c >> s & 31) * f + .5) << s for s in (0, 5, 10)))
    face = [part(g, f) for f in FACE]
    line = [part(l, f) for f in LINE]
    edge = [part(e, f) for f in EDGE]
    for i, k in enumerate((0, 2, 3, 5)):                # the lines stay visible
        line[i] = darker(face[k], face[k], .8, line[i])
        edge[i] = darker(face[k], line[i], .6, edge[i])
    return (0, 0xFFF, *face, *line, *edge)
