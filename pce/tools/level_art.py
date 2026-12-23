#!/usr/bin/env python3
"""A level's picture for the PC Engine: for every 8x8 tile of the map, what each pixel is meant to be.

The objects and their art are the Game Boy Color version's (tools/compose.py), stacked in the same
order, but each pixel keeps its own meaning (ROLES) instead of being fitted into the cell's one
palette: the PC Engine has 16 palettes and chooses one per 8x8 tile.
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
import compose
import gd_objects as GO
import level_objects as LO

TMX = REPO / "levels/chr_data/tmx"
SKY = 0                         # the moving background shows
ROLES = ("sky", "dark", "black", "white", "player", "player2", "mid sky", "light sky", "deep sky")
# The ground's own art where a level uses it as blocks (mt_renderer.c gnd_look_tab): its two tile rows
GROUND_ART = {"fd_ground_bottom": ("fill", "fill"), "fd_bg6": ("fill", "fill"),
              "fd_ground_edge_bottom": ("fill", "edge turned"), "fd_bg5": ("fill", "edge turned"),
              "fd_ground_edge_top": ("edge", "fill"), "fd_ground_top": ("edge", "fill")}
PALS = {p: tuple(ROLES.index(r) for r in c) for p, c in {**compose.COLOURS, 3: ("sky", "dark", "black", "black")}.items()}


def cells(path):
    """({(cell x, cell y): [(key, dx, dy, transform)] bottom to top}, width, height) with the end wall"""
    root = ET.parse(path).getroot()
    w, h = int(root.get("width")), int(root.get("height")) - GO.ROWS_BELOW
    out = {}
    for z, (key, x, y, flags) in enumerate(LO.tmx_objects(root) + LO.end_wall(w, h)):
        for c, part in LO.cells_of(key, x, y, flags).items():
            cell = out.setdefault(c, {})
            cell[part] = max(cell.get(part, z), z)
    w += GO.END_WALL_COLS
    return {c: sorted(p, key=p.get) for c, p in out.items() if 0 <= c[0] < w and 0 <= c[1] < h}, w, h


def cell_look(parts):
    """the cell's four 8x8 quarters: 64 roles, None (only background) or a GROUND_ART name. One with an object that
    turns: the roles of its GO.SPIN_FRAMES pictures, one after the other"""
    look = frame_look(parts, 0)
    if any(LO.composer().moves(p) for p in parts):
        more = [frame_look(parts, f) for f in range(1, GO.SPIN_FRAMES)]
        for q, a in enumerate(zip(look, *more)):
            if len(set(a)) > 1:
                look[q] = sum((t or (0,) * 64 for t in a), ())
    return look


def frame_look(parts, frame):
    co = LO.composer()
    out = []
    for q in range(4):
        cqx, cqy = q % 2, q // 2
        acc = [0] * 64
        hide = co.covered(parts, q)
        ground = None
        for key, dx, dy, tf in parts:
            oq = ((cqx * 8 - dx) // 8, (cqy * 8 - dy) // 8)
            if oq not in LO.mask(key, GO.TRANSFORMS[tf]) or key in GO.INVISIBLE or hide and key in GO.GROUND_DECO:
                continue
            px = co.quarter(1, key, tf, oq, frame)
            if px == compose.GROUND:
                ground = GROUND_ART[key][cqy]
                continue
            if px is None:
                continue
            ground = None
            if key in GO.CGB_RECOLOUR:
                px = [GO.CGB_RECOLOUR[key].get(v, v) for v in px]
            pal = PALS.get(co.opal[key], PALS[0])       # (4, the ground's: only fd_fake_block)
            opaque = (co.kind[key] == "solid" and key not in GO.OUTLINE and key not in GO.GDA_KEYS) or key in compose.FILLS
            for i in range(64):
                if opaque or px[i]:
                    acc[i] = pal[px[i]]
        out.append(ground or (tuple(acc) if any(acc) else None))
    return out


def tiles(name):
    """rows x columns of 8x8 looks, above the ground"""
    found, w, h = cells(TMX / f"{name}.tmx")
    grid = [[None] * (2 * w) for _ in range(2 * h)]
    seen = {}
    for (cx, cy), parts in found.items():
        k = tuple(parts)
        if k not in seen:
            seen[k] = cell_look(parts)
        for q, look in enumerate(seen[k]):
            grid[2 * cy + q // 2][2 * cx + q % 2] = look
    return grid
