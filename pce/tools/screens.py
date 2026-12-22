#!/usr/bin/env python3
"""The pictures around the levels, for build_game.py: the small sprites of effects and text in a level (fx), and
the tiles and sprites of the menus (menu). All from the Game Boy version's own art."""
import re

from PIL import Image

import sprites as S

ART = S.REPO / "pce/art"        # cut out of pictures of its menus (Game Boy Color)
TEXT = " %/0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"     # FontPusab's glyphs


def rgb(r, g, b):
    q = lambda v: int(v * 7 / 255 + .5)
    return q(g) << 6 | q(r) << 3 | q(b)


def font():
    return S.gb_tiles(S.c_array("src/graphics/Font.c", "FontPusab"))[:len(TEXT)]


def block(tiles, w):
    """8 x 8 tiles in rows of w -> rows of pixels"""
    return [sum((tiles[r * w + c][y] for c in range(w)), []) for r in range(len(tiles) // w) for y in range(8)]


def patterns(px):
    """rows of pixels -> 16 x 16 patterns, row by row"""
    h, w = -(-len(px) // 16) * 16, -(-len(px[0]) // 16) * 16
    px = [list(r) + [0] * (w - len(r)) for r in px] + [[0] * w] * (h - len(px))
    return [[tuple(px[y + j][x:x + 16]) for j in range(16)] for y in range(0, h, 16) for x in range(0, w, 16)]


def fx():
    """-> (patterns, {name: number of its first one}, the C tables)"""
    out, at = [], {}

    def add(name, px):
        at[name] = len(out)
        out.extend(patterns(px))
    f = font()
    for i, g in enumerate(f):
        add("FX_FONT" if not i else "_", g)
    word = [f[TEXT.index(c)] for c in "ATTEMPT "]
    add("FX_ATTEMPT", block(word, 8))
    blob = S.gb_tiles((S.REPO / "levels/chr_data/game_art/sprite_tiles.bin").read_bytes())
    n = int(re.search(r"SPRITE_BLOB_DEATH (\d+)", (S.REPO / "src/sprites/sprite_blob_offsets.h").read_text()).group(1))
    for i, name in enumerate(("FX_CIRCLE1", "FX_CIRCLE2", "FX_CIRCLE3", "FX_CYAN", "FX_GREEN", "FX_SMALL_CYAN", "FX_SMALL_GREEN", "FX_TINY")):
        add(name, block(blob[n + 2 * i:n + 2 * i + 2], 1))
    d = S.gb_tiles(S.c_array("src/graphics/end_fx_discs.c", "end_fx_tiles"))
    for i in range(8):                      # a quarter of each disc: two 8 x 16 halves
        t = d[4 * i:4 * i + 4]
        add("FX_DISC" if not i else "_", block([t[0], t[2], t[1], t[3]], 2))
    add("FX_STAR_BIG", block(d[32:34], 1))
    add("FX_STAR_SMALL", block(d[34:36], 1))
    g = S.gb_tiles(S.c_array("src/graphics/level_complete_gfx.c", "level_complete_text_tiles"))
    m = S.c_array("src/graphics/level_complete_gfx.c", "level_complete_text_map")
    add("FX_COMPLETE", block([g[k] if k < len(g) else [[0] * 8] * 8 for k in m], 16))
    at.pop("_")

    t = (S.REPO / "src/death_effect.c").read_text()

    def pairs(name):
        body = re.search(name + r"\[[^=]*= \{(.*?)\n\};", t, re.S).group(1)
        return [tuple(map(int, p)) for p in re.findall(r"\{(-?\d+), (-?\d+)\}", body)]
    c, p = pairs("circle_offsets"), pairs("particle_trajectories")
    p = [p[i * 36 + f] for f in range(36) for i in range(12)]
    h = ""
    for name, v in (("circle_at", c), ("particle_at", p)):
        h += f"static const s8 {name}[{len(v) * 2}] = {{\n"
        h += "".join("    " + ", ".join(f"{x}, {y}" for x, y in v[i:i + 12]) + ",\n" for i in range(0, len(v), 12)) + "};\n"
    e = (S.REPO / "src/end_wall.c").read_text()
    for name in ("pull_t", "pull_t2"):
        body = re.search(r"\b" + name + r"\[[^=]*= \{(.*?)\};", e, re.S).group(1)
        h += f"static const u8 {name}[] = {{ {' '.join(body.split())} }};\n"
    return out, at, h


def fx_colours():
    """sprite palettes 8-10: the particles and text (the game's palettes 0 and 7 stay as they are), LEVEL COMPLETE, discs"""
    return ([0, rgb(0, 0, 0), rgb(255, 255, 90), rgb(255, 180, 20)] + [0] * 12
            + [0, rgb(255, 255, 255), rgb(255, 240, 140), rgb(170, 236, 255)] + [0] * 12)
