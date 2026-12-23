#!/usr/bin/env python3
"""Packs a level for pce/src/level.s.

    python pce/tools/level_compile.py stereomadness      # sizes only

The background moves slower than the level, and shows through the objects: a tile's bit planes 0 and 1
hold the piece of background behind it (4 colours), planes 2 and 3 the object (nothing + 3 roles), so a
palette's colour is role * 4 + background. Every frame the engine rewrites planes 0 and 1 of the tiles
in use; the objects' planes never change. A role's 4 colours can depend on the background behind it,
which makes "dark" (the inside of blocks) see-through.

A SLOT is one of those tiles in VRAM: an object tile at one place of the 8 x 6 tile background pattern
(its cell). This tool plays the level and decides which slot holds what in every column.

Column (8 px): loads, then the map.
    n, then n x slot: no longer on the screen, not to be refreshed
    n, then n x (slot, cell or $FF for a tile that never changes, first and last map row it is used in
    for as long as it stays, object tile lo, hi)
    runs of map rows that are not plain background or the ground below: row * 2, count, count x (lo, hi) ... $FF
"""
import sys
from collections import Counter
from functools import lru_cache
from itertools import accumulate, product
from pathlib import Path

from PIL import Image

import level_art as A
import level_colours as LC

SPEED = 714 / 256               # pixels a frame (src/gameplay.c SCROLL_SPEED_FP)
FADE_FRAMES = {"instant": 0, "0.3 s": 18, "0.5 s": 30, "1 s": 60, "2 s": 120, "4 s": 240, "10 s": 600}
PLAYER_X = 80                   # where the player will stand on the screen
GROUND_ROWS = 6                 # tiles of ground under the level
AHEAD = 34                      # a column is written when the camera's is this many before it
SLOTS = 256
MAP_WORDS = 64 * 64
V_SLOTS = 0x1000                # VRAM (words): the map, the slots, the plain background, the ground
V_SKY = V_SLOTS + SLOTS * 16
V_GROUND = V_SKY + 48 * 16
BLANKING, PIECE = (36 + GROUND_ROWS * 8) * 455, 133  # cycles: from the ground's first line to the next picture (about), one tile's refresh
SHADE = {"border": 177 / 256, "body": 215 / 256}        # BG SHADES = GDA's, as the game starts with
GROUND_SHADES = (1, .8, .62, .46, .32)
PLAYER, PLAYER2 = (123, 255, 0), (0, 255, 255)
ART = A.REPO / "levels/chr_data/game_art"
BG_TRIGGER, GROUND_TRIGGER = 256, 257
NEAREST = {"player2": ("player", "white"), "player": ("player2", "white"), "white": ("player",),
           "mid sky": ("dark",), "light sky": ("mid sky", "dark"), "deep sky": ("dark", "black"), "dark": ("mid sky", "deep sky")}


def pattern(name, w, h):
    im = Image.open(ART / name).convert("L").crop((0, 0, w, h))
    return [[im.getpixel((x, y)) // 85 for x in range(w)] for y in range(h)]


# ---------------------------------------------------------------- colours

def mix(a, b, f):
    return tuple(x + (y - x) * f for x, y in zip(a, b))


def role_colours(role, back, sky):
    """the 4 colours of a role, over each colour of the background"""
    white = (255, 255, 255)
    see = {"dark": .75, "mid sky": .75, "deep sky": .25}
    if role in see:
        return [mix((0, 0, 0), b, see[role]) for b in back]
    if role == "light sky":
        return [mix(b, white, 3 / 8) for b in back]
    if role in ("player", "player2"):                   # + a quarter of the sky (src/famidash_bg.c add_sky)
        c = PLAYER if role == "player" else PLAYER2
        return [tuple(min(255, a + b / 4) for a, b in zip(c, sky))] * 4
    return [white if role == "white" else (0, 0, 0)] * 4


def nine(c):
    """-> red, green, blue of 0-7 each, what the console has"""
    return tuple(min(7, max(0, int(v * 7 / 255 + .5))) for v in c)


SHOWN = (Path(__file__).parent / "shown.bin").read_bytes()   # red, green, blue of the 512 colours on a television (Mesen's)


def shown(c):
    i = 3 * (c[1] << 6 | c[0] << 3 | c[2])
    return SHOWN[i:i + 3]


@lru_cache(None)
def darker(top, above, f, plain):
    """the colour (0-7 each) for `f` of `top`: `plain`, unless it can hardly be told from `above`; then the nearest in
    its hue that can. Only 8 steps a channel: rounded one by one, two shades often become the same colour and the
    picture between them is gone"""
    light = lambda c: .3 * shown(c)[0] + .59 * shown(c)[1] + .11 * shown(c)[2]
    tint = lambda c: [v / (sum(shown(c)) + 30) for v in shown(c)]
    step = max(.13 * light(top), 3)
    clear = lambda c: light(above) - light(c) >= step
    if clear(plain):
        return plain
    want, hue = [v * f for v in shown(top)], tint(top)
    under = [c for c in product(*(range(v + 1) for v in above)) if c != above] or [above]
    return min([c for c in under if clear(c)] or under, key=lambda c: sum((a - b) ** 2 for a, b in zip(shown(c), want)) / (light(top) + 10) ** 2
               + 12 * sum((a - b) ** 2 for a, b in zip(tint(c), hue)))


def full(c):
    return tuple(v * 255 / 7 for v in c)


def palettes(sets, sky, ground):
    """background palettes as 9-bit PC Engine colours: one per set of roles, then the ground's"""
    part = lambda c, f: nine([v * f for v in c])
    top = nine(sky)
    body = darker(top, top, SHADE["body"], part(sky, SHADE["body"]))
    back = [full(c) for c in (top, darker(top, body, SHADE["border"], part(sky, SHADE["border"])), body, body)]
    out = []
    for s in sets:
        p = list(back)
        for r in s:
            c = role_colours(r, back, sky)
            if r in ("dark", "mid sky"):                # darker than what is behind them, also after rounding
                c = [full(darker(nine(b), nine(b), .75, nine(v))) if nine(b) == nine(v) else v for b, v in zip(back, c)]
            p += c
        out.append(p + [(0, 0, 0)] * (16 - len(p)))
    g = [nine(ground)]                                  # five shades, each darker than the last (ground_tiles)
    for f in GROUND_SHADES[1:]:
        g.append(darker(g[0], g[-1], f, part(ground, f)))
    out.append([sky, (255, 255, 255)] + [full(c) for c in g] + [(0, 0, 0)] * 9)
    return tuple(b[1] << 6 | b[0] << 3 | b[2] for p in out for b in map(nine, p))


def colour_steps(name, sets, last):
    """[(camera x, palettes)]: every change of any colour, fades included"""
    root = A.ET.parse(A.TMX / f"{name}.tmx").getroot()
    props = {p.get("name"): p.get("value") for p in root.findall("properties/property")}
    rgb = lambda s: tuple(LC.rgb(s) >> k & 255 for k in (16, 8, 0))
    first = next(int(t.get("firstgid")) for t in root.findall("tileset") if t.get("source", "").endswith("sprites.tsx"))
    now = {BG_TRIGGER: rgb(props.get("BG colour", LC.DEFAULT_LEVEL)), GROUND_TRIGGER: rgb(props.get("Ground colour", LC.DEFAULT_LEVEL))}
    fades = {}
    todo = []
    for g in root.findall("objectgroup"):
        for o in g.findall("object"):
            k = (int(o.get("gid", first)) & 0x1FFFFFFF) - first
            if g.get("name") == "SP" and k in now:
                p = {q.get("name"): q.get("value") for q in o.findall("properties/property")}
                todo.append((float(o.get("x")), k, rgb(p.get("Colour", LC.DEFAULT_TRIGGER)), FADE_FRAMES[p.get("Fade", "0.3 s")]))
    todo.sort(key=lambda t: t[0])
    out = []
    for frame in range(int(last / SPEED) + 2):
        x = frame * SPEED                               # of the player; the camera is PLAYER_X behind
        while todo and todo[0][0] <= x:
            _, k, c, n = todo.pop(0)
            fades[k] = (now[k], c, frame, n)
        for k, (a, b, f0, n) in list(fades.items()):
            f = min(1, (frame - f0) / n) if n else 1
            now[k] = mix(a, b, f)
            if f == 1:
                del fades[k]
        p = palettes(sets, now[BG_TRIGGER], now[GROUND_TRIGGER])
        if not out or p != out[-1][1]:
            out.append((max(0, int(x) - PLAYER_X), p))
    # several steps at one camera x (the start): the last counts
    return [s for i, s in enumerate(out) if i + 1 == len(out) or out[i + 1][0] != s[0]]


# ---------------------------------------------------------------- tiles

def role_sets(looks):
    """as few sets of 3 roles as hold every tile's; a tile with more loses the rarest to the nearest"""
    fixed = {}
    for t in looks:
        n = Counter(A.ROLES[v] for v in t if v)
        swap = {}
        while len(n) > 3:
            r = min(n, key=n.get)
            to = next((x for x in NEAREST.get(r, ()) if x in n), max(n, key=n.get))
            n[to] += n.pop(r)
            swap = {k: to if v == r else v for k, v in swap.items()} | {r: to}
        fixed[t] = tuple(None if not v else swap.get(A.ROLES[v], A.ROLES[v]) for v in t)
    need = sorted({frozenset(t) - {None} for t in fixed.values()}, key=lambda s: (-len(s), sorted(s)))
    sets = []
    for s in need:
        if any(s <= o for o in sets):
            continue
        fit = next((i for i, o in enumerate(sets) if len(s | o) <= 3), None)
        if fit is None:
            sets.append(set(s))
        else:
            sets[fit] |= s
    if len(sets) > 15:
        raise SystemExit(f"{len(sets)} palettes")
    return [sorted(s) for s in sets], fixed


def planes(px, lo):
    """8 words of a tile: bit planes `lo` and `lo` + 1 of its 64 colours"""
    out = bytearray()
    for y in range(8):
        for k in (lo, lo + 1):
            out.append(sum((px[y * 8 + x] >> k & 1) << (7 - x) for x in range(8)))
    return bytes(out)


def ground_rows():
    """name -> 8 rows of 64 pixels: the ground's 6 tile rows (the edge first), getting darker downwards in dithered steps
    like Geometry Dash Advance's; the edge turned upside down and the plain fill, for blocks"""
    g = pattern("ground_preview.png", 64, 16)

    def shade(v, x, y):                                 # y: from the first row under the white line
        if not v:
            return 1
        k = 0 if y < 10 else (x + y) & 1 if y < 18 else 1 if y < 28 else 1 + ((x + y) & 1) if y < 36 else 2
        return 2 + (v - 1 + k if v > 1 else k > 1)
    rows = {"edge": [[shade(v, x, y - 1) for x, v in enumerate(r)] for y, r in enumerate(g[:8])]}
    for n in range(1, GROUND_ROWS):
        rows["fill" if n == 1 else n] = [[shade(v, x, n * 8 + y - 1) for x, v in enumerate(r)] for y, r in enumerate(g[8:])]
    rows["edge turned"] = [[shade(v, x, 0) for x, v in enumerate(r)] for r in g[7::-1]]
    rows["plain"] = [[shade(v, x, 20) for x, v in enumerate(r)] for r in g[8:]]
    return rows


def ground_tiles(turned=False):
    """VRAM tiles, 8 of each of ground_rows, or their mirror image"""
    rows, data = ground_rows(), bytearray()
    for r in rows.values():
        for i in range(8):
            px = [r[y][63 - i * 8 - x if turned else i * 8 + x] for y in range(8) for x in range(8)]
            data += planes(px, 0) + planes(px, 2)
    where = {k: n * 8 for n, k in enumerate(rows)}
    return bytes(data), where | {"fill": where["plain"]}


def back_strips():
    """the background, one strip of 8 px a pixel offset: 64 x (48 + 48) rows, as planes 0 and 1"""
    b = pattern("parallax_preview.png", 64, 48)
    out = bytearray()
    for x in range(64):
        for y in range(96):
            row = [b[y % 48][(x + i) % 64] for i in range(8)]
            out += bytes(sum((v >> k & 1) << (7 - i) for i, v in enumerate(row)) for k in (0, 1))
    return bytes(out)


def compile_level(name):
    grid = A.tiles(name)
    w = len(grid[0])
    grid += [["edge" if not y else "fill"] * w for y in range(GROUND_ROWS)]
    if len(grid) > 64:
        raise SystemExit(f"{name}: {len(grid)} tile rows, the map has 64")
    looks = {t for r in grid for t in r if isinstance(t, tuple)}
    sets, fixed = role_sets(looks)
    see = {A.ROLES.index(r) for r in ("sky", "dark", "mid sky", "deep sky", "light sky")}
    ids, tiles, info = {}, [], {}
    for t in sorted(looks):
        f = fixed[t]
        s = next(i for i, s in enumerate(sets) if set(f) - {None} <= set(s))
        px = tuple(0 if r is None else (sets[s].index(r) + 1) * 4 for r in f)
        d = planes(px, 2)
        if d not in ids:
            ids[d] = len(tiles)
            tiles.append(d)
        # (the same planes can be used with two palettes)
        info[t] = (ids[d], s, bool(see & set(t)))
    ground, where = ground_tiles()
    gpal = len(sets) << 12

    def inst(x, y):
        t, _, moves = info[grid[y][x]]
        return t, ((x % 8) * 6 + y % 6 if moves else 0xFF)

    uses = {}
    for x in range(w):
        for y in range(len(grid)):
            if isinstance(grid[y][x], tuple):
                uses.setdefault(inst(x, y), []).append((x, y))
    # Slots run from the top of the level to the bottom: `pass` refreshes them in that order, ahead of the
    # beam. A row's place in the order: how many of the tiles are above it
    above = [0] * (len(grid) + 1)
    for at in uses.values():
        for y in {y for _, y in at}:
            above[y + 1] += len({x // 32 for x, yy in at if yy == y})
    above = list(accumulate(above))
    lead = 99999
    at_cols = {k: {} for k in uses}                     # tile -> column -> its rows there
    for k, at in uses.items():
        for x, y in at:
            at_cols[k].setdefault(x, []).append(y)

    def highest(k, x):
        """the highest row tile k is used in from column x until it has left the screen"""
        row, end = 99, x
        for u, ys in at_cols[k].items():
            if u >= x:
                if u > end + AHEAD:
                    break
                end, row = u, min(row, *ys, 99)
        return row

    holds, slot_of, until = [None] * SLOTS, {}, [-99] * SLOTS     # until: the last column a slot is seen in
    cols, busiest, seen_max, loads_max, life = [], 0, 0, 0, {}
    recs, live = [], set()
    for x in range(w):
        rows = {}
        for y in range(len(grid)):
            if isinstance(grid[y][x], tuple):
                rows.setdefault(inst(x, y), []).append(y)
        gone = sorted(s for s in live if until[s] < x - AHEAD)
        live -= set(gone)
        for s in gone:                                  # (seen again later: loaded again)
            del slot_of[holds[s]]
        loads = []
        for k, ys in rows.items():
            if k not in slot_of:
                free = [s for s in range(SLOTS) if until[s] < x - AHEAD - 1]
                if not free:
                    raise SystemExit(f"{name}: column {x} needs more than {SLOTS} slots")
                s = min(free, key=lambda s: abs(s - above[highest(k, x)] * SLOTS // above[-1]))
                if slot_of.get(holds[s]) == s:
                    del slot_of[holds[s]]
                holds[s], slot_of[k] = k, s
                life[k] = [s, k[1], 63, 0, k[0]]     # one list a stay: its rows grow while it lasts
                loads.append(life[k])
                if k[1] < 255:
                    live.add(s)
            until[slot_of[k]] = x
            life[k][2], life[k][3] = min(life[k][2], ys[0]), max(life[k][3], ys[-1])
        busiest = max(busiest, sum(1 for u in until if u >= x - AHEAD))
        seen_max = max(seen_max, sum(1 for s in live if life[holds[s]][3] >= 32))
        # with the picture at the bottom of the level: cycles between a slot's refresh and the beam
        time = BLANKING - 48 * PIECE
        for s in range(SLOTS):
            now = s in live and life[holds[s]][3] >= len(grid) - 28
            time -= PIECE if now else 4
            if now:
                seen = [y for u in range(max(0, x - AHEAD), x + 1) for y in at_cols[holds[s]].get(u, ()) if y >= len(grid) - 28]
                if seen:
                    lead = min(lead, time + (min(seen) - len(grid) + 28) * 8 * 455)
        loads_max = max(loads_max, len(loads))
        words = [None] * len(grid)
        for y, r in enumerate(grid[:-GROUND_ROWS]):
            t = r[x]
            if isinstance(t, tuple):
                words[y] = (V_SLOTS >> 4) + slot_of[inst(x, y)] | info[t][1] << 12
            elif t:
                words[y] = (V_GROUND >> 4) + where[t] + x % 8 | gpal
        rec = bytearray()
        y = 0
        while y < len(words):
            if words[y] is None:
                y += 1
                continue
            n = y
            while n < len(words) and words[n] is not None:
                n += 1
            rec += bytes([2 * y, n - y]) + b"".join(v.to_bytes(2, "little") for v in words[y:n])
            y = n
        recs.append((gone, loads, bytes(rec + b"\xff")))
    for gone, loads, runs in recs:
        head = b"".join(bytes([s, c, a, b, t & 255, t >> 8]) for s, c, a, b, t in loads)
        cols.append(bytes([len(gone), *gone, len(loads)]) + head + runs)
    blank = b"".join(((V_SKY >> 4) + i * 6 + y % 6 if y < len(grid) - GROUND_ROWS else
                      (V_GROUND >> 4) + where[grid[y][0]] + i | gpal).to_bytes(2, "little")
                     for i in range(8) for y in range(len(grid)))
    return dict(name=name, width=w, rows=len(grid), cols=cols, tiles=b"".join(tiles), sets=sets, ground=ground,
                colours=colour_steps(name, sets, w * 8), blank=blank, busiest=busiest, lead=lead, seen=seen_max, loads=loads_max, grid=grid, info=info)


if __name__ == "__main__":
    for n in sys.argv[1:] or ["stereomadness"]:
        c = compile_level(n)
        print(f"{n}: {c['width']} columns {sum(map(len, c['cols']))} bytes (longest {max(map(len, c['cols']))}), "
              f"{len(c['tiles']) // 16} object tiles, palettes {c['sets']}, {len(c['colours'])} colour steps, "
              f"at most {c['busiest']} slots ({c['seen']} to refresh in the level's lower half), {c['loads']} loads a column; the refresh is {c['lead']} cycles ahead of the beam at least")
