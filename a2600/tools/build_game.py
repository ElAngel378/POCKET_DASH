#!/usr/bin/env python3
"""Build a2600/bin/pocketdash.a26: a menu, Dry Out, Stereo Madness, Back on Track and Polargeist. 64 KB (EF) with 128 bytes of RAM (SC).
(32 KB, the first two: git tag atari-2600-32k.)

    python a2600/tools/build_game.py

A level has a quarter of the cartridge to itself: src/game.s is assembled once for each. The levels come from the Game Boy
game's own files (levels/), the songs from a2600/music."""
import functools
import json
import math
import random
import re
import xml.etree.ElementTree as ET

import gb_rules
import gen_kernel
import icons
import menu
import stella_guess
import tia_song
import tia_view
from build_musictest import A, CC65, REPO, run

# tall: long rows of big spikes, drawn by the playfield (below a ceiling, on the ground); half blocks in the lower half
# of a cell; objects that share a row by a timetable. low: such rows of teeth also near the ground, where no pit is close;
# slab: the colour of half blocks; crowd: no decorations where that many objects are on screen at once (time);
# time: the timers before and after the picture (together 79); beat: beats per minute, frames per beat;
# stacks: objects on top of each other are placed together (faster; Stereo Madness's bank has no room for it)
LEVELS = [
    {"key": "dryout", "song": "DryOut", "beat": (145, 24.75), "name": ("DRY", "OUT"), "tall": 0, "stacks": 1, "sky": 0x40,
     "deco": {"10044": "ball", "10045": "ball", "10046": "chain"}},
    {"key": "stereomadness", "song": "StereoMadness", "slab": 0, "time": (38, 41), "beat": (160, 22.5), "name": ("STEREO", "MADNESS"), "tall": 1, "sky": 0x80,
     "deco": {"6145": "ball", "6146": "ball", "6148": "ball", "6147": "hang", "6163": "hang"}},
    {"key": "backontrack", "song": "BackOnTrack", "beat": (142, 25.25), "name": ("BACK ON", "TRACK"), "tall": 1, "low": 1, "stacks": 1, "crowd": 5, "sky": 0x50,
     "deco": {"10044": "ball", "10045": "ball", "10046": "chain"}},
    {"key": "polargeist", "song": "Polargeist", "time": (42, 37), "beat": (163, 22), "name": ("POLAR", "GEIST"), "tall": 1, "low": 1, "stacks": 1, "crowd": 5, "slab": 0, "sky": 0xC0,
     "deco": {"10044": "ball", "10045": "ball", "10046": "chain"}},
]
CUBEX = 40
# the Game Boy's player starts at the level's left edge, here at x = 40: with three more columns the song and the level
# start together (48 - 40 pixels, 3 frames, are the time the sound takes)
LEAD = 3
L = B = COLS = None                                      # the level at hand, its build folder, its columns


def use(i):
    global L, B, COLS
    L = LEVELS[i]
    B = A / "build" / L["key"]
    B.mkdir(parents=True, exist_ok=True)
    KINDS["slab"] = KINDS["slab"][0], L.get("slab", 0x5A)
    COLS = (REPO / "levels" / "level_data" / f"{L['key']}.bin").stat().st_size // 64 + LEAD



def rows(name, vals, per=16):
    vals = list(vals)
    return f"{name}:" + "".join("\n        .byte " + ", ".join(v if isinstance(v, str) else f"${v & 255:02X}" for v in vals[i:i + per])
                               for i in range(0, len(vals), per)) + "\n"


# ---------------------------------------------------------------- the level
@functools.cache
def cells_of(key):
    """[column][row 0-63]: src/level_collision.c kinds, as the Game Boy build made them"""
    data = REPO / "levels" / "level_data"
    raw = (data / f"{L['key']}.bin").read_bytes()
    raw = raw[:64] * LEAD + raw
    novel = json.loads((data / f"{L['key']}_novel.json").read_text())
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
    table = [7 if v == 0x20 else v for v in table]       # (solid in its left half: here all of it)
    return [[table[raw[x * 64 + r]] for r in range(64)] for x in range(COLS)]


def collision():
    return cells_of(L["key"])


# spikes as src/player.c has them (spike_shape): where in its cell each kind kills, x and y from - to
SPIKES = {8: ((4, 8), (4, 11)), 0x10: ((5, 7), (11, 15)), 0x17: ((0, 15), (11, 15)),
          0x34: ((2, 5), (8, 15)), 0x35: ((10, 12), (8, 15)), 0x11: ((5, 7), (0, 5)), 1: ((10, 15), (6, 8))}
OUTER, MIDDLE = ((3, 12), (3, 14)), ((6, 15), (8,))      # the cube's points: x, y


def spikes():
    """the kinds this level has"""
    here = {v for col in collision() for v in col} | {8, 0x10}
    return [k for k in SPIKES if k in here]


def spike_tables():
    """game.s spikes: per kind and y (x) of the cube in its row (column), which points can hit: 1, 2 the outer ones
    in the upper, lower row, 4, 8 the middle ones; x: 10, 20 outer, middle ones in the first column, 40, 80 in the second"""
    at = [0] * 16 * len(spikes())
    for k, ((x0, x1), (y0, y1)) in enumerate(SPIKES[k] for k in spikes()):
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
SOLID = (5, 6, 7, 9)                                     # 5 the upper half, 6 the lower half
PIT = 0x100                                              # small spikes (0x10) that look like a pit
TALL, TEETH, SPRITE = 0x200, 0x400, 0x800                # `tall` levels, added to a spike: how it is drawn


def level(cells):
    """the tables of bank 3, and {(row from the ground up, column): kind} of the spikes"""
    find = {}
    ids, as_pit = [], drawn_as_pit(cells)
    for x in range(COLS):
        col = [v if v not in (0x0A, 0x0B) else 0 for v in cells[x][48:]]
        if x in as_pit:
            col[15] = PIT
        if L["tall"]:
            for i, v in enumerate(col):
                if v in (8, 0x11):
                    k = long_rows(cells).get((15 - i, x))
                    col[i] |= {"floor": TALL, "ceiling": TEETH, None: SPRITE if v == 0x11 else 0}[k]
        ids.append(find.setdefault(tuple(col), len(find)))
    views, view = {}, [[], [], []]                       # (solid upper half, lower half, hazards, small ones, their kind)
    lo, hi, flags = [], [], []
    for col in find:
        draw = sum(1 << 15 - i for i, v in enumerate(col) if v in SOLID and (v != 6 or not L["tall"]))
        lo.append(draw & 255)
        if L["tall"]:
            hi.append(draw >> 8)
            flags.append(0x80 * (col[15] in (0x17, PIT) or col[15] & TALL > 0) | 0x40 * any(v & TEETH for v in col) |
                         0x10 * (TEETH | 0x11 in col) |
                         0x20 * (col[15] & TALL > 0))
        else:
            draw &= 0x3FFF                               # (the two top rows never come on screen)
            hi.append(draw >> 8 | 0x80 * (col[15] in (0x17, PIT)) | 0x40 * (0x11 in col))
        for w, top in enumerate(WINDOWS):
            c = [v if v == PIT else v & 255 for v in col[top - 48:top - 40]]
            if 0x10 in c and 0x11 in c:                  # only one kind fits: five of the teeth in the long rows do not kill
                assert L["tall"]
                c = [0 if v == 0x11 else v for v in c]
            up, low, haz, small, kind = 0, 0, 0, 0, set()
            for i, v in enumerate(c):
                up |= (v in (5, 7, 9)) << i
                low |= (v in (6, 7, 9)) << i
                haz |= (v == 8) << i
                if v and v not in SOLID and v != 8:
                    small |= 1 << i
                    kind.add(0x10 if v == PIT else v)
            assert len(kind) < 2, (col, kind)
            k = spikes().index(kind.pop()) * 16 if kind else 0
            view[w].append(views.setdefault((up, low, haz, small, k), len(views)))
    assert L["tall"] or not any(5 in cells[x][48:] for x in range(290, COLS)), "a half block where gravity is upwards"
    print(f"{len(find)} different columns, {len(views)} different views")
    text = rows("drawLo", lo) + rows("drawHi", hi) + (rows("flags", flags) if L["tall"] else "")
    text += "".join(rows(f"window{w}", v) for w, v in enumerate(view))
    if L["tall"]:                                        # the small ones and their kind: one table, by a few pairs
        pairs = sorted({v[3:] for v in views})
        text += rows("smallBits", [p[0] for p in pairs]) + rows("smallSort", [p[1] for p in pairs])
        text += "".join(rows(n, v) for n, v in zip(("upper", "lower", "hazard", "small"),
                                                   zip(*((*v[:3], pairs.index(v[3:])) for v in views))))
    else:
        text += "".join(rows(n, v) for n, v in zip(("upper", "lower", "hazard", "small", "smallKind"), zip(*views)))
    # stretches of teeth below a ceiling
    rowsOf = [next((63 - r for r in range(48, 64) if (long_rows(cells).get((63 - r, x)) == "ceiling" if L["tall"] else
                                                      cells[x][r] == 0x11)), None) for x in range(COLS)]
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


def long_rows(cells, memo={}):
    """`tall` levels: {(row from the ground up, column): "floor" or "ceiling"}, spikes the playfield draws"""
    if L["key"] in memo:
        return memo[L["key"]]
    out, taken = {}, []
    runs = []
    for r in range(48, 64):
        for kind in (8, 0x11):
            x = 0
            while x < COLS:
                n = 0
                while x + n < COLS and cells[x + n][r] == kind:
                    n += 1
                if n > 3:
                    runs.append((-n, x, r, cells[x][r - 1] in SOLID))
                x += n + 1
    for n, x, r, below in sorted(runs):
        near = [cells[c][63] for c in range(max(x - 14, 0), min(x - n + 15, COLS))]
        free = r < 58 or L.get("low") and 0x17 not in near and not any(near[i:i + 4] == [near[i]] * 4 for i, v in enumerate(near) if v in (8, 0x10))
        if below and free and all(r == q or x - n + 14 < a or b + 14 < x for a, b, q in taken):  # one row at a time, not with pits
            taken.append((x, x - n, r))
            out |= {(63 - r, x + i): "ceiling" for i in range(-n)}
        elif not below and r == 63:
            out |= {(0, x + i): "floor" for i in range(-n)}
    memo[L["key"]] = out
    return out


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
            elif v == 1:
                found[63 - r, x] = "left"
            elif v == 0x10 or 0x20 <= v < 0x3A:
                found[63 - r, x] = "low"
            elif L["tall"] and v in (6, 0x11):
                found[63 - r, x] = "slab" if v == 6 else "high"
    if L["tall"]:
        for k in long_rows(cells):
            found.pop(k, None)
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
                while k not in ("left", "right", "trio") and n < (6 if L["tall"] else 3) and found.get((r, x + n)) == k:
                    n += 1
                most = 2 if k == "high" else 3           # (no room for a shape of three)
                if n > most:                             # two objects that overlap: only their ends take turns
                    objs.append((x + n - most, r, k, most))
                objs.append((x, r, k, min(n, most)))
            x += n
    # portals, pads, orbs and coins
    coin = 0
    for x, y, what in gb_rules.things():
        if what in ("pad", "orb", "coin", "blue", "flat"):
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
    root = ET.parse(REPO / "levels" / "chr_data" / "tmx" / f"{L['key']}.tmx").getroot()
    for o in root.iter("object"):
        kind = L["deco"].get(o.get("gid"))
        x, r = int(float(o.get("x"))) // 16 + LEAD, 27 - int(float(o.get("y"))) // 16   # its row, from the ground up
        if kind and x < COLS and 0 <= r < 16:
            deco[r, x] = kind
    kept = 0
    for (r, x), k in sorted(deco.items(), key=lambda d: d[0][1]):
        near = any((r, x + d) in busy for d in range(-12, 13)) or L["tall"] and long_rows(cells).get((r, x))
        near = near or max(sum(a <= o[0] < a + 10 for o in objs) for a in range(x - 9, x + 1)) >= L.get("crowd", 99)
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


def timetable(objs):
    """which of 4 frames each object is drawn in, so that all that share a row on screen get their turn"""
    out = []
    for i, a in enumerate(objs):
        near = [j for j, b in enumerate(objs) if j != i and a[1] == b[1] and b[0] - a[0] - a[3] < 9 and a[0] - b[0] - b[3] < 9]
        out.append(near)
    when = [0] * len(objs)
    for i in range(len(objs)):                           # everyone one frame, then what is left over
        free = [f for f in range(4) if not any(when[j] >> f & 1 for j in out[i])]
        assert free, objs[i]
        when[i] = 1 << (2 if free[0] == 1 and 2 in free else free[0])
    for again in range(3):
        for i in range(len(objs)):
            busy = 0
            for j in out[i]:
                busy |= when[j]
            free = [f for f in range(4) if not (busy | when[i]) >> f & 1]
            if free:
                old = next(f for f in range(4) if when[i] >> f & 1)
                when[i] |= 1 << (old ^ 2 if old ^ 2 in free else free[0])
    return when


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
DOUBLE = lambda k: k in ("left", "right", "pad", "blue", "orb") or k[:4] in ("coin", "cube", "ship") or k[:2] == "up" and k != "up" or k[:4] == "down" and k != "down"
GREEN, CYAN = icons.GREEN, icons.CYAN
SHIP = icons.SHIP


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
    "blue": ([(g, 0) for g in (0,) * 9 + (0x7E, 0xFF, 0xFF)], 0x9C),
    "flat": ([(g, 0) for g in (0, 0, 0x7E, 0xC3, 0xC3, 0x7E) + (0,) * 6], 0x9C),                  # four times as wide
    "orb": ([(g, 0) for g in (0, 0, 0x3C, 0x7E, 0xC3, 0xDB, 0xDB, 0xC3, 0x7E, 0x3C, 0, 0)], 0x1C),
    "coin0": (COIN, 3), "coin1": (COIN, 5), "coin2": (COIN, 9),
    "ball": ([(g, 0) for g in (0, 0, 0x06, 0x0F, 0x0F, 0x06, 0, 0x06, 0, 0x06, 0, 0x06)], 0xCC),
    "hang": ([(g, 0) for g in (0, 0, 0x06, 0, 0x06, 0, 0x06, 0x0F, 0x0F, 0x06, 0, 0)], 0xCC),
    "high": (spike([0, 0, 6, 6, 3, 2, 1] + [0] * 5), 0x0E),
    "slab": ([(0, 0)] * 6 + [(0xFF, 8)] * 6, 0x5A),
    "chain": ([(g, 0) for g in (0, 0, 0x06, 0x09, 0x06, 0, 0x06, 0x09, 0x06, 0, 0x0F, 0x0F)], 0xCC),
}
COPIES = {1: 0, 2: 1, 3: 3}
use(0)


def in_order(order, objs, blank, grp, nus, at, same, alone=True):
    """alone: also the pictures of one or two of a kind that only comes in threes: at the screen's edges"""
    for k in order:
        shape = KINDS[k][0]
        if (key := (tuple(shape), DOUBLE(k))) in same:
            at[k] = same[key]
            continue
        n = blank(k)
        while n and not grp[-1]:
            grp.pop(), nus.pop()
            n -= 1
        many = [o[3] for o in objs if o[2] == k] + [1] * alone
        same[key] = at[k] = len(grp) - 12 * (min(many) - 1)
        for n in range(min(many), max(many) + 1):
            for g, w in reversed(shape):                 # Y counts down
                # the missile shows when bit 4 of GRP1 is set (ENAM1 takes GRP1 / 8)
                assert not w or g & 0x10, (k, g, w)
                grp.append(g)
                nus.append(5 if DOUBLE(k) else 7 if k in ("trio", "flat") else ({0: 0, 1: 0, 2: 1, 4: 2, 8: 3}[w] << 4) | COPIES[n])


def shapes(objs):
    kinds = {k: KINDS[k] for k in KINDS if any(o[2] == k for o in objs)}
    # empty lines are shared: those at the end of one with those at the start of the next
    blank = lambda k: next((i for i, (g, _) in enumerate(reversed(KINDS[k][0])) if g), 12)
    order, luck = sorted(kinds, key=lambda k: -blank(k)), random.Random(1)
    top = lambda k: next(i for i, (g, _) in enumerate(KINDS[k][0]) if g)
    pairs = [k for k in kinds if min(o[3] for o in objs if o[2] == k) == 2]
    tries = 0
    while True:                                          # an order that fits in a page
        # no room for the one that is left of a pair at the edge: the pair after the empty lines, so there is nothing
        alone = tries < 3000
        tries += 1
        if not alone:
            assert len(pairs) == 1 and all(min(o[3] for o in objs if o[2] == k) < 3 for k in kinds) and tries < 9000, pairs
            order.remove(pairs[0])
            order.insert(0, pairs[0])
        grp, nus, at, same = [0] * 12, [0] * 12, {}, {}
        in_order(order, objs, blank, grp, nus, at, same, alone)
        if len(grp) <= 256:
            break
        rest, order = list(order), []
        while rest:                                      # the next one: as much in common as there is, or nearly
            gain = lambda k: min(top(order[-1]) if order else 12, blank(k)) + luck.random() * 3
            order.append(max(rest, key=gain))
            rest.remove(order[-1])
    for g, (shape, _) in kinds.items():
        for v, w in shape:
            assert w or DOUBLE(g) or g in ("trio", "flat") or not v & 0x10, (g, hex(v))
    # icon 0, 8 angles of a quarter turn: 12 empty lines around each; its colours, a line each
    cube, cube_at, tint = [0] * 12, [], [GREEN] * 12
    for f in range(8):
        cube_at.append(len(cube) - 12)
        cube += icons.square(f * 90 / 8)[::-1] + [0] * 12
        tint += (icons.TINTS[0] if f else icons.FLAT)[::-1] + [GREEN] * 12
    # the faces, 7 angles of half a turn, 12 lines further: so their colours go between those of icon 0
    faces, face_at = [0] * 24, []
    for f in range(icons.STEPS):
        face_at.append(len(faces) - 12)
        faces += icons.face(f * 30)[::-1] + [0] * 12
        tint[24 + 24 * f:36 + 24 * f] = icons.TINTS[1][::-1]
    more = [[GREEN] * 24 for _ in (2, 3)]
    for i, t in zip((2, 3), more):
        for f in range(icons.STEPS):
            t += icons.TINTS[i][::-1] + icons.SHIPS[i][::-1] + [GREEN] * 3
        del t[-12:]
    # the ship: 3 lines before a turned cube's place, where the cube's colours are cyan for its top 6 lines, green below
    ship, ship_at = [0] * 33, []
    for tilt in (1, 0, -1):                              # up, level, down: its columns shifted
        lines = []
        for yy in range(12):
            b = 0
            for xx in range(8):
                y = yy + round((xx - 3.5) * .4 * tilt)
                b |= (0 <= y < 12 and SHIP[y][xx] == "#") << 7 - xx
            lines.append(b)
        ship_at.append(len(ship) - 12)
        ship += lines[::-1] + [0] * 12
    print(f"shapes: {len(grp)} lines" + ("" if alone else f", no single {pairs[0]}"))
    assert alone or at[pairs[0]] == 0
    assert len(grp) <= 256 and len(cube) <= 256
    pad = lambda v: v + [0] * (256 - len(v))
    edges = ground()
    page = lambda name, v, *regs: rows(name, v) + "".join(rows("gr" + r, edges[r]) for r in regs) + rows(
        name + "x", [0] * (208 - len(v)))                # (what is left of the page: the ground's tables)
    (B / "shapes.inc").write_text(rows("s1", pad(grp)) + rows("s2", pad(nus)) + page("s3", cube, "P0L", "P1L", "P2L"))
    assert all(tint[33 + 24 * i + 11 - yy] == (CYAN if yy < 6 else GREEN) for i in range(3) for yy in range(2, 9))
    (B / "tints.inc").write_text(page("s5", tint, "P0R", "P1R", "P2R"))
    (B / "kernel.inc").write_text(kernel(faces, more, ship[:93 + 12]))
    assert not any(cube[:12] + faces[:12] + ship[:12]), "CUBENONE"
    return at, cube_at + ship_at + face_at


def kernel(faces, more, ship):
    """what comes after the five pages of pictures: every piece where it fits, line A's versions in the gaps"""
    top, slots, (rows_b, rows_low, rows_8, teeth) = gen_kernel.generate()
    slots = iter(slots.values())
    slot = lambda n=1: "".join(next(slots) for _ in range(n))
    page = "        .align 256\n"
    out = page + rows("faces", faces) + slot() + "        .res $F4 - (* - faces)\n"
    out += rows("pitRow", [10] * 4 + ([9] * 4 + [0] * 4 if L["tall"] else [9] * 3 + [0] * 5))
    out += page + rows("tint2", more[0]) + slot() + page + rows("tint3", more[1]) + slot()
    out += page + rows_b + slot() + page + rows_low + slot(2)
    out += page + rows_8 + slot(3)
    out += page + teeth + "topLine:\n" + top + page
    out += rows("s4", ship) + slot()     # (its first 12 lines: where the ship is not)
    out += "draw:   lda INTIM\n        bne draw\n        sta WSYNC\n        jmp topLine\n"
    assert next(slots, None) is None
    return out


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


def faded():
    """the stages of a level by its own colours, the slow fades in steps"""
    root = ET.parse(REPO / "levels" / "chr_data" / "tmx" / f"{L['key']}.tmx").getroot()
    prop = lambda o, n: next((p.get("value") for p in o.iter("property") if p.get("name") == n), None)
    rgb = lambda c: tuple(bytes.fromhex(c[3:]))
    top = root.find("properties")
    now = {"sky": rgb(prop(top, "BG colour")), "floor": rgb(prop(top, "Ground colour"))}
    turns = {}
    for o in root.iter("object"):
        what = {"6359": "sky", "6360": "floor", "10257": "sky", "10258": "floor"}.get(o.get("gid"))
        if what:
            turns.setdefault(int(float(o.get("x"))) // 16, {})[what] = \
                rgb(prop(o, "Colour")), float((prop(o, "Fade") or "0").replace("instant", "0").split()[0])
    out = []

    def shown(c):                                        # Stella's reds are one step further
        return {0x30: 0x40, 0x40: 0x50}.get(hue(c), hue(c))

    def stage(x):
        sky, floor = now["sky"], now["floor"]
        h = shown(sky) if max(sky) > 24 else 0
        light = "black" if not h else ["light", "light", "mid", "mid", "dark"][min(len(out), 4)] if x < 120 else "mid"
        g = 0x04 if max(floor) < 30 else shown(floor) | (2 if max(floor) < 60 else 6)
        if not out or out[-1][1:] != (h, light, h, g):
            out.append((x, h, light, h, g))
    stage(0)
    for x, change in sorted(turns.items()):
        while len(out) > 1 and out[-1][0] >= x + 7:      # a slow fade that the next change cuts short
            out.pop()
        was, n = dict(now), max(1, round(max(t for _, t in change.values()) * 1.2))
        for i in range(1, n + 1):
            for k, (c, _) in change.items():
                now[k] = tuple(round(a + (b - a) * i / n) for a, b in zip(was[k], c))
            stage(x + 7 + (i - 1) * 9)
    print("colours:", [(x, hex(a), b, hex(g)) for x, a, b, _, g in out])
    return out


def stages():
    """by the column at the right edge"""
    return [(x and x + LEAD, *rest) for x, *rest in level_stages()]


def level_stages():
    """the rest from the level's own colour changes, 7 columns ahead of the player: the right edge"""
    if L["key"] != "dryout":
        return faded()
    sky, floor = (0, 0, 0), (0, 0, 0)
    change = {}
    root = ET.parse(REPO / "levels" / "chr_data" / "tmx" / f"{L['key']}.tmx").getroot()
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


def lift(y):
    """src/gameplay.c update_camera_y: how high above the ground a ship's corridor starts, in double lines"""
    return max(0, (1024 - ((y - 40 & ~15) + 160)) * 3 // 4)


KIND = {"cube": 0, "ship": 1, "down": 2, "up": 3, "pad": 4, "orb": 5, "coin": 6, "blue": 10, "flat": 11}


BOXES = {"cube": (0, 16, -3, 52), "ship": (0, 16, -3, 52), "down": (1, 14, 4, 40), "up": (1, 14, 4, 40), "pad": (0, 15, 13, 3),
         "orb": (0, 16, -1, 18), "coin": (1, 15, 1, 15), "blue": (0, 15, 13, 3), "flat": (4, 40, 1, 14)}


def touches():
    """src/sp_draw.c touch_object: where the player's top left corner is when it touches each"""
    out, coin = [], 0
    for x, y, what in gb_rules.things():
        y -= 48 * 16
        xo, w, yo, h = BOXES[what]
        x0, x1, y0, y1 = x + xo - 16, x + xo + w - 1, y + yo - 16, y + yo + h - 1
        assert y0 >= 0, (x, what)
        out.append((x0 - CUBEX, x1 - x0 + 1, y0, min(y1 - y0 + 1, 255), 9 if what == "ship" and lift(y + 768) else KIND[what] + coin * (what == "coin")))
        coin += what == "coin"
    out.sort()
    pairs = [(a, b) for a, b in zip(out, out[1:]) if b[0] <= a[0] + a[1] + 8]
    # two at a time: the button counts for one of them only (`tused`); the third one may come a frame late
    assert all(sum(k in (4, 6, 7, 8) for k in (a[4], b[4])) for a, b in pairs), pairs
    assert all(c[0] > a[0] + a[1] for a, c in zip(out, out[2:]))
    out += [(0x7000, 1, 0, 1, 0)] * 2
    x, w, y, h, k = zip(*out)
    sizes = [BOXES[n] for n in ("cube", "ship", "down", "up", "pad", "orb", "coin", "coin", "coin", "ship", "blue", "flat")]
    blue = any(what == "blue" for _, _, what in gb_rules.things())
    sizes = sizes[:max(k) + 1]                           # (width and height: by the kind)
    return (rows("txlo", x) + rows("txhi", (v >> 8 for v in x)) + rows("tylo", y) + rows("tkind", k) +
            rows("kindW", (b[1] + 16 for b in sizes)) + rows("kindH", (b[3] + 16 for b in sizes)) +
            f"PAIRED = {int(bool(pairs))}\nBLUE = {int(blue)}\n")


def hold():
    """the songs have whole frames per bar: how many times two frames until one of these waits a frame, so that a beat is as
    long as in the Game Boy's level (714 / 256 pixels in 1 / 59.7275 s; here 711 / 256 a frame). 0: never"""
    bpm, frames = L["beat"]
    late = 60 / bpm * 59.7275 * 714 / 711 / frames - 1
    return round(1 / late / 2) if late > .001 else 0


def half(i, labs=None):
    """a level's 16 KB, its labels; labs: those of the others, for the menu"""
    use(i)
    print(f"---- {L['key']}")
    cells = collision()
    map_text = level(cells)
    objs = objects(cells)
    at, cube_at = shapes(objs)
    text = menu.tables(LEVELS, rows)[i]
    if i == 1:                                           # where the menu finds the names
        text += f"MDATA = {labs[0]['mdata']}\nMNAMES = {labs[2]['namesAll']}\n"
    (B / "menu.inc").write_text(text)
    if i == 2:
        text, which, pics = menu.icon_select(rows)
        (B / "iconwhich.inc").write_text(which)
        (B / "iconpics.inc").write_text(pics)
        (B / "iconselect.inc").write_text(text + f"IMUSIC = {labs[0]['music']}\n")
    src = (A / "src" / "musictest.s").read_text()
    a = src.index("music:  dec wait,x")
    (B / "player.inc").write_text(src[a:src.index("half:   .byte", a)].replace("music:  dec", "tick:   dec"))
    regs = tia_song.frames(A / "music" / f"{L['song']}.fur")
    loop = None if i else tia_song.frames(A / "music" / "MenuLoop.fur")      # the menu's song, in the first half
    # bank 3
    lums = [v for s in SETS.values() for v in (s + [s[-1]] * 24)[:24]]
    st = steps("stLo", "stSky", "stSet", "stBlock", "stGround",
               [(x, h, 24 * list(SETS).index(s), b, g) for x, h, s, b, g in stages()], [0, 0, 0, 0])
    rev = [int(f"{i:04b}"[::-1], 2) for i in range(16)]
    (B / "level.inc").write_text(
        map_text + spike_tables() +
        rows("bits", [1 << i for i in range(8)] + [0, 0]) + rows("mirrorLo", rev))
    (B / "mirror.inc").write_text(rows("mirrorHi", [v << 4 for v in rev]))
    # bank 1
    when = timetable(objs) if L["tall"] else [15] * len(objs)
    print("objects by how many of 4 frames they show in:", [sum(f"{w:b}".count("1") == n for w in when) for n in (1, 2, 3, 4)])
    typed = [(*o[1:], w) for o, w in zip(objs, when)]
    if L.get("stacks"):                                  # (row, kind, how many, when, what stands on it)
        there = {(o[0], t[0]): t for o, t in zip(objs, typed)}

        def stands(x, t):
            u = there.get((x, t[0] + 1))
            return u and t[2] == u[2] == 1 and t[3] == u[3] and KINDS[t[1]][1] == KINDS[u[1]][1] and KINDS[t[1]][1] & 1 == 0 and u
        chain = lambda x, t: (*t, chain(x, u) if (u := stands(x, t)) else ())
        carried = {(o[0], u[0]) for o, t in zip(objs, typed) if (u := stands(o[0], t))}
        both = [(o, chain(o[0], t)) for o, t in zip(objs, typed) if (o[0], t[0]) not in carried]
        objs, typed = [o for o, _ in both], [t for _, t in both]
        all_ = set(typed)
        while new := {t[4] for t in all_ if t[4]} - all_:
            all_ |= new
        types = sorted(all_, key=lambda t: (t[0], repr(t)))
        print(f"{len(carried)} objects stand on others, {len(objs)} left")
    else:
        types = sorted(set(typed))
    text = rows("obcol", [o[0] for o in objs] + [COLS + 100]) + rows("obtype", [types.index(t) for t in typed] + [0])
    text += rows("tyRow", [t[0] for t in types]) + rows("tyShape", [at[t[1]] for t in types])
    text += rows("tyCol", [KINDS[t[1]][1] for t in types]) + rows("tyNum", [t[2] for t in types])
    if L["tall"]:
        text += rows("tyWhen", [t[3] for t in types])
    text += f"STACKS = {L.get('stacks', 0)}\nFLIPS = {int(any(w in ('up', 'blue') for _, _, w in gb_rules.things()))}\n"
    if L.get("stacks"):
        text += rows("tyNext", [types.index(t[4]) if t[4] else 0 for t in types])
    text += touches() + st + rows("shades", lums) + rows("blockShade", BLOCK[::-1])
    text += "TIME1 = {}\nTIME2 = {}\n".format(*L.get("time", (41, 38)))
    text += f"HOLD = {hold()}\nSPEED = 711\nENDX = {(COLS - 10) * 16 - CUBEX}\n"
    text += f"LIFT = {max(lift(y) for x, y, what in gb_rules.things() if what == 'ship')}\n"
    text += rows("times12", (0, 12, 24)) + rows("cubeAt", cube_at) + views()
    text += rows("band", [i // 12 for i in range(120)]) + rows("band12", [12 * i + 12 for i in range(10)])
    (B / "tune.inc").write_text(rows("rightHm", [(-v & 15) << 4 for v in range(8)]) + rows("tune", [15, 12, 9, 7, 6, 7, 6, 5, 4, 5, 4, 4, 4, 4, 4, 4]) + rows("tuneVol", [10] * 9 + [9, 8, 6, 4, 2, 1, 0]))
    lab = {f"slot{s}": 0 for s in gen_kernel.SLOTS} | {"stream": 0xF300}
    fly = next(i for i in range(200) if sum(min(k // 8, 7) for k in range(1, i + 1)) > 112)
    text += f"NOTHING = 0\nCUBENONE = 0\nCUBECOL = $CE\nCUBEHM = $E0\nCOINCOL = $1E\nFLIGHT = {fly}\n"
    at_ = None
    for _ in range(4):
        if at_ != lab["stream"]:
            at_ = lab["stream"]
            pairs, starts, phr, data = tia_song.pack(regs, at_)
            if loop:
                more = tia_song.pack(loop, at_ + len(data), pairs, len(phr))
                phr, data = phr + more[2], data + more[3]
        song = f"starts: .word {starts[0]}, {starts[1]}\n" + (f"loops: .word {more[1][0]}, {more[1][1]}\n" if loop else "")
        (B / "song.inc").write_text(
            song + rows("audc", (c for c, _ in pairs)) +
            rows("audf", (f for _, f in pairs)) + rows("phlo", (p & 255 for p in phr)) +
            rows("phhi", (p >> 8 for p in phr)) + rows("stream", data))
        (B / "screen.inc").write_text(text + slot_tables(lab))
        key = L["key"]
        run(CC65 / "ca65.exe", "-g", "-D", f"HALF={i}", "-D", f"TALL={L['tall']}", "-I", B, "-o", f"{key}.o", A / "src" / "game.s")
        run(CC65 / "ld65.exe", "-C", A / "src" / "game.cfg", "-Ln", f"{key}.lbl", "-m", f"{key}.map", "-o", f"{key}.bin", f"{key}.o")
        lab = {l.split()[2][1:]: int(l.split()[1], 16) for l in (A / "build" / f"{key}.lbl").read_text().splitlines()}
    rom = (A / "build" / f"{key}.bin").read_bytes()
    assert len(rom) == 16384, len(rom)
    assert at_ == lab["stream"]
    print(", ".join(f"{seg} {int(size, 16)}" for seg, size in re.findall(
        r"^(KERNEL|LOGIC|MUSIC|SPARE|ZEROPAGE)\s+\w+\s+\w+\s+(\w+)", (A / "build" / f"{key}.map").read_text(), re.M)),
        "bytes (a bank: 3773)")
    return rom, lab


def main():
    """the cartridge, the labels of each half"""
    made = {}
    for i in range(len(LEVELS)):
        if i != 1:
            made[i] = half(i, {k: lab for k, (_, lab) in made.items()})
    made[1] = half(1, {i: lab for i, (_, lab) in made.items()})
    made = [made[i] for i in range(len(LEVELS))]
    rom = b"".join(r for r, _ in made)
    assert all(len(set(rom[a + 0xFC0:a + 0xFD4])) > 9 and rom[a + 0xFC0:a + 0xFD4] == rom[0xFC0:0xFD4] for a in range(0, len(rom), 4096))
    rom += (b"\xff" * 0xFC0 + rom[0xFC0:0x1000]) * (16 - len(rom) // 4096)          # nothing, but the way to the title
    assert stella_guess.joystick(rom) and not stella_guess.paddles(rom), ("Stella would plug in paddles", stella_guess.paddles(rom))
    out = A / "bin" / "pocketdash.a26"
    out.write_bytes(rom)
    print(out)
    return rom, [lab for _, lab in made]


if __name__ == "__main__":
    import build_game                                    # (the copy that gb_rules.py asks for the level)
    build_game.main()
