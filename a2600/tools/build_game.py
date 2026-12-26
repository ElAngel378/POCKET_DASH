#!/usr/bin/env python3
"""Build a2600/bin/dryout.a26, Dry Out.

    python a2600/tools/build_game.py

The level comes from the Game Boy game's own files (levels/), the song from a2600/music/DryOut.fur."""
import json
import math
import re
import xml.etree.ElementTree as ET

import gb_rules
import gen_kernel
import tia_song
import tia_view
from build_musictest import A, CC65, REPO, run

B = A / "build"
COLS = 841                                               # the map's columns
CUBEX = 40


def rows(name, vals, per=16):
    vals = list(vals)
    return f"{name}:" + "".join("\n        .byte " + ", ".join(f"${v & 255:02X}" for v in vals[i:i + per])
                               for i in range(0, len(vals), per)) + "\n"


# ---------------------------------------------------------------- the level
def collision():
    """[column][row 0-63]: src/level_collision.c kinds, as the Game Boy build made them"""
    data = REPO / "levels" / "level_data"
    raw = (data / "dryout.bin").read_bytes()
    novel = json.loads((data / "dryout_novel.json").read_text())
    names = {n: int(v, 16) for n, v in re.findall(r"#define (COL_\w+)\s+(0x[0-9A-Fa-f]+)",
                                                  (REPO / "include" / "collision.h").read_text())}
    table = None
    for f in ("famidash_metatiles_dmg.c", "famidash_metatiles.c"):
        text = (REPO / "include" / f).read_text()
        if table is None and "famidash_metatile_collision[" in text:
            a = text.index("{", text.index("famidash_metatile_collision["))
            body = re.sub(r"//[^\n]*|/\*.*?\*/", "", text[a + 1:text.index("};", a)], flags=re.S)
            table = [eval(v, {}, names) for v in (s.strip() for s in body.split(",")) if v]
    table += [0] * (256 - len(table))
    for m, d in novel.items():
        table[int(m)] = d["col"]
    return [[table[raw[x * 64 + r]] for r in range(64)] for x in range(COLS)]


# spikes as src/player.c has them (spike_shape): where in its cell each kind kills, x and y from - to
SPIKES = {8: ((4, 8), (4, 11)), 0x10: ((5, 7), (11, 15)), 0x17: ((0, 15), (11, 15)),
          0x34: ((2, 5), (8, 15)), 0x35: ((10, 12), (8, 15)), 0x11: ((5, 7), (0, 5))}
OUTER, MIDDLE = ((3, 12), (3, 14)), ((6, 15), (8,))      # the cube's points: x, y


def spike_tables():
    """game.s spikes: per kind and y (x) of the cube in its row (column), which points can hit: 1, 2 the outer ones
    in the upper, lower row, 4, 8 the middle ones; x: 10, 20 outer, middle ones in the first column, 40, 80 in the second"""
    at = [0] * 128
    for k, ((x0, x1), (y0, y1)) in enumerate(SPIKES.values()):
        for p in range(16):
            for bit, (px, py) in ((1, OUTER), (4, MIDDLE)):
                for q in py:
                    if y0 <= (p + q & 15) <= y1:
                        at[k * 16 + p] |= bit << (p + q >> 4)
                for q in px:
                    if x0 <= (p + q & 15) <= x1:
                        at[k * 16 + p] |= (16 if bit == 1 else 32) << (p + q >> 4) * 2
    return rows("spikeAt", at)


ROWS = range(48, 64)                                     # the map rows the game knows
WINDOWS = (48, 52, 56)                                   # ... and sees 8 of at a time
SOLID = (5, 7, 9)
PIT = 0x100                                              # small spikes (0x10) that look like a pit


def level(cells):
    """the tables of bank 3, and {(row from the ground up, column): kind} of the spikes"""
    find = {}
    ids, as_pit = [], drawn_as_pit(cells)
    for x in range(COLS):
        col = [v if v not in (0x0A, 0x0B) else 0 for v in cells[x][48:]]
        if x in as_pit:
            col[15] = PIT
        ids.append(find.setdefault(tuple(col), len(find)))
    views, view = {}, [[], [], []]                       # (solid upper half, lower half, hazards, small ones, their kind)
    lo, hi = [], []
    for col in find:
        draw = sum(1 << 15 - i for i, v in enumerate(col) if v in SOLID)
        lo.append(draw & 255)
        draw &= 0x3FFF                                   # (the two top rows never come on screen)
        hi.append(draw >> 8 | 0x80 * (col[15] in (0x17, PIT)) | 0x40 * (0x11 in col))
        for w, top in enumerate(WINDOWS):
            c = col[top - 48:top - 40]
            up, low, haz, small, kind = 0, 0, 0, 0, set()
            for i, v in enumerate(c):
                up |= (v in SOLID) << i
                low |= (v in (7, 9)) << i
                haz |= (v == 8) << i
                if v and v not in SOLID and v != 8:
                    small |= 1 << i
                    kind.add(0x10 if v == PIT else v)
            assert len(kind) < 2, (col, kind)
            k = list(SPIKES).index(kind.pop()) * 16 if kind else 0
            view[w].append(views.setdefault((up, low, haz, small, k), len(views)))
    assert not any(5 in cells[x][48:] for x in range(290, COLS)), "a half block where gravity is upwards"
    print(f"{len(find)} different columns, {len(views)} different views")
    text = rows("drawLo", lo) + rows("drawHi", hi)
    text += "".join(rows(f"window{w}", v) for w, v in enumerate(view))
    text += "".join(rows(n, v) for n, v in zip(("upper", "lower", "hazard", "small", "smallKind"), zip(*views)))
    # stretches of teeth below a ceiling
    rowsOf = [next((63 - r for r in range(48, 64) if cells[x][r] == 0x11), None) for x in range(COLS)]
    spans, x = [], 0
    marks = [x for x in range(COLS) if rowsOf[x] is not None]
    for x in marks:
        if spans and spans[-1][2] == rowsOf[x] and x - spans[-1][1] < 24:
            spans[-1][1] = x
        else:
            spans.append([x, x, rowsOf[x]])
    turns = [t for a, b, r in spans for t in ((a - 2, r), (b + 12, 255))]
    print("teeth below a ceiling:", spans)
    text += steps("wcol", "wval", turns, [255])
    text += rows("MAP", ids + [ids[-1]] * 2)
    return text


def steps(col, *names_rows):
    """columns (their low bytes) with values, none more than 100 columns after another, for `rcol - col` < 128"""
    *names, turns, before = names_rows
    out, at = [], 0
    last = before
    for x, *v in [*turns, (COLS + 60, *before)]:
        while x - at > 100:
            at += 100
            out.append((at, *last))
        out.append((x, *v))
        at, last = x, v
    return rows(col, [o[0] for o in out]) + "".join(rows(n, [o[1 + i] for o in out]) for i, n in enumerate(names))


def drawn_as_pit(cells):
    """columns of long rows of small spikes on the ground: like pits, the playfield draws them"""
    low = [cells[x][63] == 0x10 for x in range(COLS)]
    return {x for x in range(COLS) if any(all(low[a:a + 4]) for a in range(max(x - 3, 0), x + 1))}


def objects(cells):
    """[(column, row from the ground up, kind, how many side by side)]"""
    at = lambda x, r: cells[x][r] if 0 <= x < COLS and r < 64 else 7
    is_solid = lambda v: v in SOLID
    found = {}
    for x in range(COLS):
        for r in ROWS:
            v = at(x, r)
            if v == 8:
                found[63 - r, x] = ("up" if is_solid(at(x, r + 1)) else "down" if is_solid(at(x, r - 1)) else
                                    "left" if is_solid(at(x + 1, r)) else "right" if is_solid(at(x - 1, r)) else "up")
            elif v == 0x10 or 0x20 <= v < 0x3A:
                found[63 - r, x] = "low"
    for x in drawn_as_pit(cells):
        del found[0, x]
    for r, x in sorted(found):                           # a spike between two halves of small ones: one picture
        if [found.get((r, x + i)) for i in range(3)] == ["low", "up", "low"] and at(x, 63 - r) == 0x35:
            found[r, x] = "trio"
            del found[r, x + 1], found[r, x + 2]
    objs = []
    for r in range(16):
        x = 0
        while x < COLS:
            k = found.get((r, x))
            n = 1
            if k:
                while k not in ("left", "right", "trio") and n < 3 and found.get((r, x + n)) == k:
                    n += 1
                objs.append((x, r, k, n))
            x += n
    # portals, pads, orbs and coins
    coin = 0
    for x, y, what in gb_rules.things():
        if what in ("pad", "orb", "coin"):
            kind = what
            if what == "coin":
                kind, coin = f"coin{coin}", coin + 1
            objs.append((x // 16, 63 - y // 16, kind, 1))
        else:                                            # 48 pixels high, 36 double lines: a piece per row
            bottom = round((1024 - y - 48) * 3 / 4 / 12 - .5) * 12 + 6      # (always the same four pieces)
            for r in range(bottom // 12, (bottom + 35) // 12 + 1):
                piece = tuple(portal(r * 12 + i - bottom) for i in range(12))
                name = f"{what}{bottom % 12}.{r - bottom // 12}"
                KINDS[name] = [(g, 0) for g in piece[::-1]], PORTALS[what]
                objs.append((x // 16, r, name, 1))
    busy = {(r, x) for x, r, k, n in objs}
    # the antennas and chains (TMX sprites)
    deco = {}
    root = ET.parse(REPO / "levels" / "chr_data" / "tmx" / "dryout.tmx").getroot()
    for o in root.iter("object"):
        kind = {"10044": "ball", "10045": "ball", "10046": "chain"}.get(o.get("gid"))
        x, r = int(float(o.get("x"))) // 16, 27 - int(float(o.get("y"))) // 16   # its row, from the ground up
        if kind and x < COLS and 0 <= r < 16:
            deco[r, x] = kind
    kept = 0
    for (r, x), k in sorted(deco.items(), key=lambda d: d[0][1]):
        near = any((r, x + d) in busy for d in range(-12, 13))
        if not near and at(x, 63 - r) not in SOLID:      # a decoration never makes a spike flicker
            objs.append((x, r, k, 1))
            busy.add((r, x))
            kept += 1
    objs.sort()
    three = [(a, b, c) for a in objs for b in objs for c in objs if a[1] == b[1] == c[1] and a[0] < b[0] < c[0]
             and c[0] - a[0] - a[3] < 9]
    turns = sum(1 for i, a in enumerate(objs) for b in objs[i + 1:] if a[1] == b[1] and b[0] - a[0] - a[3] < 9)
    print(f"{len(objs)} objects, {kept} of {len(deco)} decorations, {turns} pairs take turns, {len(three)} times three in a row")
    for t in three:
        print("   three:", t)
    return objs


# ---------------------------------------------------------------- pictures
# an object: per double line (top first, 12; the first two stay empty: its colour comes after them) (left edge, right edge) from its middle:
# GRP1 is 8 clocks, the middle after the 6th; the missile goes on from there, 1, 2, 4 or 8 wide
WIDE = {0: 0, 3: 1, 4: 2, 6: 4, 10: 8}


def spike(widths, right=None):
    out = []
    for i, w in enumerate(widths):
        r = widths[i] if right is None else right[i]
        g = 0
        for k in range(8):
            d = k - 6                                    # 0: the first dot right of the middle
            if -w <= d < min(r, 2):
                g |= 0x80 >> k
        out.append((g, WIDE.get(r, 0)))
    return out


COIN = [(g, 0) for g in (0, 0, 0x3C, 0x7E, 0xE7, 0xDF, 0xDF, 0xE7, 0x7E, 0x3C, 0, 0)]
PORTALS = {"cube": 0xCA, "ship": 0x5A, "up": 0x1C, "down": 0x9A}
DOUBLE = lambda k: k in ("left", "right", "pad", "orb") or k[:4] in ("coin", "cube", "ship") or k[:2] == "up" and k != "up" or k[:4] == "down" and k != "down"
GREEN, CYAN = 0xCE, 0xAE
CUBE = ["#######", "#.....#", *["#.###.#"] * 6, "#.....#", "#######"]
SHIP = ["........", "........", "...###..", "...#.#..", "...###..", "#..###..", "##......", "###.####", "########", ".#######", "..#####.",
        "...##..."]


def portal(h):
    """its line h (0 at the bottom .. 35): an oval ring"""
    if not 0 <= h < 36:
        return 0
    g = 0
    for x in range(8):
        d = math.hypot((x - 3.5) / 4, (h - 17.5) / 18)
        g |= (.62 < d < 1.02) << 7 - x
    return g


KINDS = {                                                # shape, colour
    "up": (spike([0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 6, 6]), 0x0E),
    "down": (spike([0, 0, 6, 6, 4, 4, 3, 3, 2, 2, 1, 1]), 0x0E),
    "low": (spike([0] * 8 + [2, 3, 6, 6]), 0x0E),
    "left": ([(0xFE & (1 << w + 1) - 2, 0) for w in (0, 0, 1, 2, 4, 5, 7, 7, 5, 4, 2, 1)], 0x0E),   # drawn twice as wide
    "right": ([(0xFF & -(1 << 8 - w) if w else 0, 0) for w in (0, 0, 1, 2, 4, 5, 7, 7, 5, 4, 2, 1)], 0x0E),
    "trio": ([(g, 0) for g in (0, 0, 4, 4, 4, 4, 4, 0x0E, 0x0E, 0x0E, 0x2F, 0x2F)], 0x0E),
    "pad": ([(g, 0) for g in (0,) * 9 + (0x7E, 0xFF, 0xFF)], 0x1E),
    "orb": ([(g, 0) for g in (0, 0, 0x3C, 0x7E, 0xC3, 0xDB, 0xDB, 0xC3, 0x7E, 0x3C, 0, 0)], 0x1C),
    "coin0": (COIN, 3), "coin1": (COIN, 5), "coin2": (COIN, 9),
    "ball": ([(g, 0) for g in (0, 0, 0x06, 0x0F, 0x0F, 0x06, 0, 0x06, 0, 0x06, 0, 0x06)], 0xCC),
    "chain": ([(g, 0) for g in (0, 0, 0x06, 0x09, 0x06, 0, 0x06, 0x09, 0x06, 0, 0x0F, 0x0F)], 0xCC),
}
COPIES = {1: 0, 2: 1, 3: 3}


def shapes(objs):
    grp, nus, at, same = [0] * 12, [0] * 12, {}, {}
    # empty lines are shared: those at the end of one with those at the start of the next
    blank = lambda k: next((i for i, (g, _) in enumerate(reversed(KINDS[k][0])) if g), 12)
    for k in sorted(KINDS, key=lambda k: -blank(k)):
        shape = KINDS[k][0]
        if (key := (tuple(shape), DOUBLE(k))) in same:
            at[k] = same[key]
            continue
        n = blank(k)
        while n and not grp[-1]:
            grp.pop(), nus.pop()
            n -= 1
        same[key] = at[k] = len(grp)
        for n in range(1, max((o[3] for o in objs if o[2] == k), default=1) + 1):
            for g, w in reversed(shape):                 # Y counts down
                # the missile shows when bit 4 of GRP1 is set (ENAM1 takes GRP1 / 8)
                assert not w or g & 0x10, (k, g, w)
                grp.append(g)
                nus.append(5 if DOUBLE(k) else 7 if k == "trio" else ({0: 0, 1: 0, 2: 1, 4: 2, 8: 3}[w] << 4) | COPIES[n])
    for g, (shape, _) in KINDS.items():
        for v, w in shape:
            assert w or DOUBLE(g) or g == "trio" or not v & 0x10, (g, hex(v))
    # the cube, a square in a square, 8 angles of a quarter turn: 12 empty lines around each; its colours, a line each
    cube, cube_at, tint = [0] * 12, [], [GREEN] * 12
    for f in range(8):
        lines, a = [0, 0, *(int(v.replace("#", "1").replace(".", "0") + "0", 2) for v in CUBE)], math.radians(f * 90 / 8)
        if f:
            side = .8 + .06 * abs(f - 4) / 4             # as big as the straight one
            lines = []
            for yy in range(12):
                b = 0
                for xx in range(8):
                    hit = 0
                    for i in range(6):
                        for j in range(6):
                            u, v = ((xx + (i + .5) / 6) / 4 - 1) / side, ((yy + (j + .5) / 6) / 6 - 1) / side
                            p, q = u * math.cos(a) + v * math.sin(a), v * math.cos(a) - u * math.sin(a)
                            d = max(abs(p), abs(q))
                            hit += d < .46 or .7 < d < 1
                    b |= (hit >= 18) << 7 - xx
                lines.append(b)
        cube_at.append(len(cube) - 12)
        cube += lines[::-1] + [0] * 12
        core = (4, 10) if not f else (3, 9)
        tint += [CYAN if core[0] <= yy < core[1] else GREEN for yy in range(11, -1, -1)] + [GREEN] * 12
    # the ship: 3 lines before a turned cube's place, where the cube's colours are cyan for its top 6 lines, green below
    ship = [0] * 33
    for tilt in (1, 0, -1):                              # up, level, down: its columns shifted
        lines = []
        for yy in range(12):
            b = 0
            for xx in range(8):
                y = yy + round((xx - 3.5) * .4 * tilt)
                b |= (0 <= y < 12 and SHIP[y][xx] == "#") << 7 - xx
            lines.append(b)
        cube_at.append(len(ship) - 12)
        ship += lines[::-1] + [0] * 12
    print(f"shapes: {len(grp)} lines")
    assert len(grp) <= 256 and len(cube) <= 256
    pad = lambda v: v + [0] * (256 - len(v))
    edges = ground()
    page = lambda name, v, *regs: rows(name, v) + "".join(rows("gr" + r, edges[r]) for r in regs) + rows(
        name + "x", [0] * (208 - len(v)))                # (what is left of the page: the ground's tables)
    (B / "shapes.inc").write_text(rows("s1", pad(grp)) + rows("s2", pad(nus)) + page("s3", cube, "P0L", "P1L", "P2L"))
    assert all(tint[33 + 24 * i + 11 - yy] == (CYAN if yy < 6 else GREEN) for i in range(3) for yy in range(2, 12))
    (B / "tints.inc").write_text(page("s5", tint, "P0R", "P1R", "P2R") + rows("s4", ship))
    return at, cube_at


def ground():
    """the ground tiles' edges, a tile = 16 playfield dots"""
    regs = {k: [] for k in gen_kernel.PF}
    for ph in range(16):
        dots = [(i + ph) % 16 == 15 for i in range(40)]
        for side, d in (("L", dots[:20]), ("R", dots[20:])):
            regs["P0" + side].append(sum(d[i] << 4 + i for i in range(4)))
            regs["P1" + side].append(sum(d[4 + i] << 7 - i for i in range(8)))
            regs["P2" + side].append(sum(d[12 + i] << i for i in range(8)))
    return regs


# ---------------------------------------------------------------- colours
# the sky's brightness, from the ground up
SETS = {"light": [8, 8, 6, 6, 4, 4, 2], "mid": [8, 6, 6, 4, 4, 4, 2], "dark": [6, 6, 4, 4, 4, 2, 2],
        "dim": [4, 2, 2, 2, 0, 0, 0], "black": [0]}
# from which column on the right: sky, its brightness, blocks, ground
STAGES = [(0, 0x40, "light", 0x40, 0x46), (22, 0x40, "mid", 0x40, 0x46), (46, 0x40, "dark", 0x40, 0x46),
          (68, 0x30, "dark", 0x30, 0x46), (100, 0x40, "dark", 0x40, 0x46), (112, 0x50, "dark", 0x50, 0x56),
          (124, 0x60, "dark", 0x60, 0x66), (138, 0x70, "dark", 0x70, 0x76), (152, 0x80, "dark", 0x80, 0x86),
          (170, 0x80, "mid", 0x80, 0x86)]


def hue(rgb):
    """the 2600's nearest colour, without its brightness"""
    dist = lambda c: sum((a - b) ** 2 for a, b in zip(tia_view.colour(c), rgb))
    return min((c for c in range(0x10, 0x100) if not c & 1), key=dist) & 0xF0


def stages():
    """the rest from the level's own colour changes, 7 columns ahead of the player: the right edge"""
    sky, floor = (0, 0, 0), (0, 0, 0)
    change = {}
    root = ET.parse(REPO / "levels" / "chr_data" / "tmx" / "dryout.tmx").getroot()
    for o in root.iter("object"):
        c = next((p.get("value") for p in o.iter("property") if p.get("name") == "Colour"), None)
        x = int(float(o.get("x"))) // 16
        if c and x > 200:
            change.setdefault(x, {})[o.get("gid")] = tuple(bytes.fromhex(c[3:]))
    out = list(STAGES)
    for x in sorted(change):
        sky, floor = change[x].get("10257", sky), change[x].get("10258", floor)
        h = hue(sky) if max(sky) else 0
        light = "black" if not max(sky) else "dim" if max(sky) < 120 else "mid"
        g = 0x04 if not max(floor) else hue(floor) | (2 if max(floor) < 60 else 6)
        out.append((x + 7, h, light, h, g))
    return out


BLOCK = [14, 0, 0, 0, 2, 0, 0, 0, 2, 0, 0, 0]             # from the top


def slot_tables(lab):
    lo, hi, hm = [], [], []
    for i in range(35):
        x = i * 4 + 2
        s = min(s for s in gen_kernel.SLOTS if 0 <= 3 * s - 63 - x <= 15)
        lo.append(lab[f"slot{s}"] & 255)
        hi.append(lab[f"slot{s}"] >> 8)
        hm.append((3 * s - 63 - x ^ 8) << 4)
    return rows("slotLo", lo) + rows("slotHi", hi) + rows("slotHm", hm)


def views():
    """game.s `view`: from cam - base * 12 (0 .. 22): the top band, its first double line, where the bottom band stops,
    lines of ground tiles"""
    out = []
    for q in range(23):
        q = {1: 0, 2: 3, 9: 8, 10: 11, 13: 12, 14: 15, 22: 21}.get(q, q)      # (bands of less than 3 or 2 double lines)
        top = q + 84
        out.append(((top - 1) // 12, (top - 1) % 12, (q - 12 if q > 11 else -1) & 255, 16 - 2 * q if q < 9 else 0x80))
    return "".join(rows(n, v) for n, v in zip(("viewTop", "viewYs", "viewStop", "viewGround"), zip(*out)))


KIND = {"cube": 0, "ship": 1, "down": 2, "up": 3, "pad": 4, "orb": 5, "coin": 6}


def touches():
    """src/sp_draw.c touch_object: where the player's top left corner is when it touches each"""
    out, coin = [], 0
    for x, y, what in gb_rules.things():
        y -= 48 * 16
        xo, w, yo, h = {"cube": (0, 16, -3, 52), "ship": (0, 16, -3, 52), "down": (1, 14, 4, 40), "up": (1, 14, 4, 40),
                        "pad": (0, 15, 13, 3), "orb": (0, 16, -1, 18), "coin": (1, 15, 1, 15)}[what]
        x0, x1, y0, y1 = x + xo - 16, x + xo + w - 1, y + yo - 16, y + yo + h - 1
        assert y0 >= 0 and (not out or x0 > out[-1][0] + out[-1][1] + 8), (x, what)
        out.append((x0 - CUBEX, x1 - x0 + 1, y0, min(y1 - y0 + 1, 255), KIND[what] + coin * (what == "coin")))
        coin += what == "coin"
    out.append((0x7000, 1, 0, 1, 0))
    x, w, y, h, k = zip(*out)
    return (rows("txlo", x) + rows("txhi", (v >> 8 for v in x)) + rows("txw", w) + rows("tylo", y) + rows("tyh", h) +
            rows("tkind", k))


def main():
    B.mkdir(exist_ok=True)
    cells = collision()
    map_text = level(cells)
    objs = objects(cells)
    at, cube_at = shapes(objs)
    (B / "kernel.inc").write_text(gen_kernel.generate())
    src = (A / "src" / "musictest.s").read_text()
    a = src.index("music:  dec wait,x")
    (B / "player.inc").write_text(src[a:src.index("half:   .byte", a)].replace("music:  dec", "tick:   dec"))
    regs = tia_song.frames(A / "music" / "DryOut.fur")
    # bank 3
    lums = [v for s in SETS.values() for v in (s + [s[-1]] * 24)[:24]]
    st = steps("stLo", "stSky", "stSet", "stBlock", "stGround",
               [(x, h, 24 * list(SETS).index(s), b, g) for x, h, s, b, g in stages()], [0, 0, 0, 0])
    rev = [int(f"{i:04b}"[::-1], 2) for i in range(16)]
    (B / "level.inc").write_text(
        map_text + spike_tables() +
        rows("bits", [1 << i for i in range(8)] + [0, 0]) + rows("mirrorLo", rev) + rows("mirrorHi", [v << 4 for v in rev]))
    # bank 1
    types = sorted({o[1:] for o in objs})
    text = rows("obcol", [o[0] for o in objs] + [COLS + 100]) + rows("obtype", [types.index(o[1:]) for o in objs] + [0])
    text += rows("tyRow", [t[0] for t in types]) + rows("tyShape", [at[t[1]] for t in types])
    text += rows("tyCol", [KINDS[t[1]][1] for t in types]) + rows("tyNum", [t[2] for t in types])
    text += touches() + st + rows("shades", lums) + rows("blockShade", BLOCK[::-1])
    text += f"SPEED = 711\nENDX = {(COLS - 10) * 16 - CUBEX}\n"
    text += rows("times12", (0, 12, 24)) + rows("cubeAt", cube_at) + views()
    text += rows("band", [i // 12 for i in range(120)]) + rows("band12", [12 * i + 12 for i in range(10)])
    text += rows("rightHm", [(-v & 15) << 4 for v in range(8)])
    text += rows("tune", [15, 12, 9, 7, 6, 7, 6, 5, 4, 5, 4, 4, 4, 4, 4, 4]) + rows("tuneVol", [10] * 9 + [9, 8, 6, 4, 2, 1, 0])
    lab = {f"slot{s}": 0 for s in gen_kernel.SLOTS} | {"stream": 0xF300}
    fly = next(i for i in range(200) if sum(min(k // 8, 7) for k in range(1, i + 1)) > 112)
    text += f"NOTHING = 0\nCUBENONE = 0\nCUBECOL = $CE\nCUBEHM = $E0\nCOINCOL = $1E\nFLIGHT = {fly}\n"
    for _ in range(3):
        pairs, starts, phr, data = tia_song.pack(regs, lab["stream"]) if lab["stream"] != 0xF300 or _ == 0 else song
        song = pairs, starts, phr, data
        pad = pairs + [(0, 0)] * (tia_song.PAIRS - len(pairs))
        (B / "song.inc").write_text(
            f"starts: .word {starts[0]}, {starts[1]}\n" + rows("audc", (c for c, _ in pad)) +
            rows("audf", (f for _, f in pad)) + rows("phlo", (p & 255 for p in phr)) +
            rows("phhi", (p >> 8 for p in phr)) + rows("stream", data))
        (B / "screen.inc").write_text(text + slot_tables(lab))
        run(CC65 / "ca65.exe", "-g", "-I", B, "-o", "g.o", A / "src" / "game.s")
        run(CC65 / "ld65.exe", "-C", A / "src" / "game.cfg", "-Ln", "g.lbl", "-m", "g.map", "-o", "g.bin", "g.o")
        lab = {l.split()[2][1:]: int(l.split()[1], 16) for l in (B / "g.lbl").read_text().splitlines()}
    rom = (B / "g.bin").read_bytes()
    assert len(rom) == 16384, len(rom)
    out = A / "bin" / "dryout.a26"
    out.write_bytes(rom)
    for seg, size in re.findall(r"^(KERNEL|LOGIC|MUSIC|SPARE|ZEROPAGE)\s+\w+\s+\w+\s+(\w+)", (B / "g.map").read_text(), re.M):
        print(f"{seg}: {int(size, 16)} bytes")
    print(out)
    return rom, lab


if __name__ == "__main__":
    main()
