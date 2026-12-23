#!/usr/bin/env python3
"""Packs a level for pce/src/engine.s.

    python pce/tools/level_pack.py stereomadness ...      # sizes only

A level is a grid of 16 x 16 cells, stored as parts of columns, 8 rows each; the same part is stored once. A cell is four
8 x 8 tiles and a collision kind. The console itself decides which tile of VRAM holds what while the level
goes by (engine.s, "slots"), so nothing here depends on the way through the level.

Blob: parts one after the other, each found by its offset (level header, build_game.py):
    columns   the parts: a cell number per row, lowest byte; with more than 256 cells the high bytes follow
    index     which of the different columns each one is; for those, where the part for rows 0-7 is, then rows 8-15, ...
              (build_game.py)
    cells     8 bytes a cell: its tiles as words (top left, top right, bottom left, bottom right)
    kinds     a byte a cell: its collision, a number in the game's list of kinds
    tiles     16 bytes a tile (bit planes 2 and 3), from tile 1 on; the first `spin` turn: their second pictures follow after
              all tiles, then their third ones
    colours   steps: camera x, how many of the level's different colours change, for each its number * 2 +
              the colour's bit 8, and the rest of it; $FFFF ends
    palettes  for each colour of the background palettes: which of a step's colours, * 2
    objects   x, y (Game Boy world), id: 5 bytes; x $FFFF ends
Tile word: bits 0-9 tile, 10: one of the ground's (+ the column's place in the pattern), 11: never shows
the background, 12-15 palette; 0: only background.
"""
import re
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import level_art as A
import level_compile as C

FIXED, STATIC = 0x400, 0x800
SLOTS = 226         # of 256 (engine.s): a tile may need two for a while, and each costs time every frame,
CROWDED = 130       # which is short where there is most to do: down to this many there
EASY = 280          # places a view may ask for before that starts
AREA = 16           # tiles: where one is crowded out it stands still in the whole area
BARELY = 6          # pixels of background a tile may show and still get a still one, everywhere
SAWS = {4, *range(8, 12), *range(0x74, 0x80)}           # src/player.c IS_SAW_MT
PITS = {12, 24}                                         # ... MT_BOTTOM_BACKGROUND_SPIKES, MT_PITSPIKES
COL_NONE = 0


def collision_table(name):
    t = (A.REPO / "src/level_collision.c").read_text()
    m = re.search(r"level_col_%s\[256\] = \{(.*?)\};" % name, t, re.S)
    if m:
        return [int(v) for v in m.group(1).replace("\n", "").split(",") if v.strip()]
    t = (A.REPO / "include/famidash_metatiles_dmg.c").read_text()
    a = t.index("famidash_metatile_collision[FAMIDASH_NUM_METATILES] =")
    return [int(v) for v in re.findall(r"\d+", t[t.index("{", a):t.index("};", a)])]


def objects(name):
    """[(x, y, id)] without the colour triggers (they are in `colours`)"""
    t = (A.REPO / f"src/sprites/{name}_sprites.c").read_text()
    t = t[t.index(f"{name}_sp[]"):t.index("};")]
    found = [tuple(map(int, m)) for m in re.findall(r"\{(\d+), (\d+), (\d+)\}", t)]
    return [o for o in found if not 128 <= o[2] < 240]


def still_tiles(grid, word, shown):
    """In crowded places (more tiles at once than slots; a tile needs one for every place in the background)
    the tiles that show the least of the background for the slots they take get a still one there, in areas of
    AREA x AREA tiles -> for every place of the grid: is it one of those?"""
    high, wide = len(grid), len(grid[0])
    v = np.array([[word[t] & 1023 if isinstance(t, tuple) else 0 for t in r] for r in grid])
    never = np.array([[isinstance(t, tuple) and bool(word[t] & STATIC) for t in r] for r in grid])
    x, y = np.meshgrid(np.arange(wide), np.arange(high))
    place = x % 8 * 6 + y % 6
    area = y // AREA * 1000 + x // AREA
    still = np.zeros((high, wide), bool)
    show = np.zeros(1024, int)
    for t in {t for r in grid for t in r if isinstance(t, tuple)}:
        show[word[t] & 1023] = max(show[word[t] & 1023], shown[t])
    for y0 in sorted({max(0, high - 25), max(0, (high - 25) * 3 // 4), max(0, (high - 25) // 2), max(0, (high - 25) // 4), 0}):
        for x0 in range(0, wide - 36, 4):
            at = np.s_[y0:y0 + 32, x0:x0 + 36]
            some = v[at] > 0
            tile, key = v[at][some], np.where((never | still)[at], 48, place[at])[some]
            pairs = np.unique(np.stack([tile, key]), axis=1)
            need = pairs.shape[1]
            if need <= CROWDED:
                continue
            all_ = np.unique(np.stack([tile, np.where(never[at], 48, place[at])[some]]), axis=1).shape[1]
            limit = max(CROWDED, SLOTS - max(0, all_ - EASY) // 1)
            if need <= limit:
                continue
            has = set(pairs[0][pairs[1] == 48].tolist())
            n, k = np.unique(pairs[0][pairs[1] < 48], return_counts=True)
            k = {int(a): int(b) - (a not in has) for a, b in zip(n, k)}
            for t in sorted((t for t in k if k[t] > 0), key=lambda t: show[t] / k[t]):
                here = np.unique(area[at][v[at] == t])
                still |= (v == t) & np.isin(area, here) & ~never
                need -= k[t]
                if need <= limit:
                    break
    return still


def has_saws(name):
    """a level without saws gives their metatile ids to blocks of its own (src/level_collision.c bg_level_info: saws)"""
    text = (A.REPO / "src/level_collision.c").read_text()
    return re.search(rf"\{{ level_col_{name}, \w+, \d+, \d+, (\d),", text)[1] != "0"


def pack(name):
    found, w, h = A.cells(A.TMX / f"{name}.tmx")
    grid = A.tiles(name)
    raw = (A.REPO / f"levels/level_data/{name}.bin").read_bytes()
    col = collision_table(name)
    saws = has_saws(name)
    looks = {t for r in grid for t in r if isinstance(t, tuple)}
    sets, fixed = C.role_sets(looks)
    see = {A.ROLES.index(r) for r in ("sky", "dark", "mid sky", "deep sky", "light sky")}
    where = C.ground_tiles()[1]
    ids, tiles, word = {}, [], {None: 0, 0: 0}
    for k, n in where.items():
        word[k] = FIXED | n | len(sets) << 12
    for t in sorted(looks, key=lambda t: (-len(t), t)):
        f = fixed[t]
        s = next(i for i, s in enumerate(sets) if set(f) - {None} <= set(s))
        d = tuple(0 if r is None else (sets[s].index(r) + 1) * 4 for r in f)
        d = tuple(C.planes(d[i:i + 64], 2) for i in range(0, len(d), 64))
        if d not in ids:                                # (those that turn come first: longest looks)
            tiles.append(d)
            ids[d] = len(tiles)
        word[t] = ids[d] | s << 12 | (0 if see & set(t) else STATIC)
    for t in looks:
        if 0 < sum(v in see for v in t) * 64 / len(t) <= BARELY:
            word[t] |= STATIC
    still = still_tiles(grid, word, {t: sum(v in see for v in t) for t in looks})
    spin = sum(len(d) > 1 for d in tiles)
    turned = [d[f] for f in range(1, A.GO.SPIN_FRAMES) for d in tiles[:spin]]
    if len(tiles) > 1023 or len(tiles) + len(turned) > 4095:
        raise SystemExit(f"{name}: {len(tiles)} tiles")

    cells, columns, index = {(0, 0, 0, 0, (0, 0)): 0}, {}, []
    for x in range(w):
        c = []
        for y in range(h):
            mt = raw[x * 64 + 64 - h + y]
            k = (col[mt], mt if mt in PITS or mt in SAWS and saws else 0)
            c.append(cells.setdefault((*(word[grid[2 * y + q // 2][2 * x + q % 2]] | (STATIC if still[2 * y + q // 2, 2 * x + q % 2] else 0) for q in range(4)), k), len(cells)))
        index.append(c)
    wide = len(cells) > 256
    refs = []                                           # for every 8 rows a part's place for each column
    for y in range(0, h, 8):
        for c in index:
            c = (c[y:y + 8] + [0] * 8)[:8]
            c = bytes(v & 255 for v in c) + (bytes(v >> 8 for v in c) if wide else b"")
            refs.append(columns.setdefault(c, len(columns)) * len(c))
    data = b"".join(columns)
    steps = C.colour_steps(name, sets, (w - 2) * 16)
    # the different colours: places that always hold the same share one
    kinds = {}
    place = [kinds.setdefault(tuple(p[i] for _, p in steps), len(kinds)) for i in range(len(steps[0][1]))]
    hues, before = bytearray(), None
    for x, p in steps:
        v = [0] * len(kinds)
        for i, k in enumerate(place):
            v[k] = p[i]
        change = [i for i in range(len(v)) if before is None or v[i] != before[i]]
        if change:
            hues += x.to_bytes(2, "little") + bytes([len(change)])
            hues += b"".join(bytes([2 * i | v[i] >> 8, v[i] & 255]) for i in change)
        before = v
    if len(kinds) > 32:
        raise SystemExit(f"{name}: {len(kinds)} colours at once")
    obj = b"".join(x.to_bytes(2, "little") + y.to_bytes(2, "little") + bytes([o]) for x, y, o in objects(name)) + b"\xff" * 5
    return dict(
        name=name, w=w, h=h, wide=wide, refs=refs, sets=sets, steps=steps, grid=grid, word=word, still=still, spin=spin, count=len(tiles), places=len(place),
        kinds=[k[4] for k in cells],
        parts=dict(columns=data, index=b"".join(r.to_bytes(3, "little") for r in refs),
                   cells=b"".join(v.to_bytes(2, "little") for k in cells for v in k[:4]), tiles=b"".join([d[0] for d in tiles] + turned),
                   colours=bytes(hues) + b"\xff\xff", palettes=bytes(2 * k for k in place), objects=obj))


def level_names():
    """the game's levels in its order"""
    sys.path.insert(0, str(A.REPO / "tools"))
    import build_levels as B
    return [p.stem.lower() for p in B.level_files()]


def try_pack(n):
    try:
        return pack(n)
    except (SystemExit, KeyError) as e:
        return f"{n}: {e!r}"


if __name__ == "__main__":
    with ProcessPoolExecutor(8) as ex:
        for p in ex.map(try_pack, sys.argv[1:] or level_names()):
            print(p if isinstance(p, str) else f"{p['name']}: {p['w']} x {p['h']}, {len(p['kinds'])} cells, {100 * p['still'].mean():.1f} % still, palettes {len(p['sets'])} + 1; " +
                  ", ".join(f"{k} {len(v)}" for k, v in p["parts"].items()) + f" = {sum(map(len, p['parts'].values()))}")
