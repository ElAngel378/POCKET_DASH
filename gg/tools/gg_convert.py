#!/usr/bin/env python3
"""Game Gear asset converter (docs/GG_RELEASE_PHASES.md, phase 3). Output: temp_gg/gfx/ (made by
the makefile for TARGET=gg, never committed).

Background: the GG runs the CGB code, so it streams each level's tiles exactly like the CGB
(tools/bg_stream.py, the same records and slots), but a GG tile is 4bpp: a CGB tile is baked
with its palette, each pixel the index of its colour in the GG palette. So a tile used with two
palettes is two GG tiles, and the pools are counted again (some levels need more slots than on CGB).

Palette layout (the same for every level except where marked). The CGB colours come from a few
sources (src/famidash_bg.c): one CGB colour per source is written to the GG (the others always
equal it). GG BG palette 0 holds the 13 colours every level has, at fixed places (so the saws,
the parallax and the ground strip are baked once), and 3 places for the colours of CGB palettes
6 and 7 (GDA shades, fading blocks), per level. A palette whose colours do not fit there goes to
GG palette 1, the sprites' palette: its colour 0 (the sky) is entry 16, which sprites never show.

Usage: python tools/gg_convert.py [--if-needed]
"""
import copy
import hashlib
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import bg_stream as BS
import build_bg_tiles as BG

OUT = ROOT / "gg" / "temp" / "gfx"

# The source of each CGB BG colour (palette, colour), src/famidash_bg.c:
# S sky, D darker sky, K black, O block outline, G ground, A accent (player colour
# 1 + sky), P1, P2 parallax shades, W white, G18 / G9 ground grid, Q quarter sky, M outline mix,
# A2 accent 2 (player colour 2 + sky)
SRC = {
    0: ("S", "D", "K", "O"),
    1: ("S", "A", "K", "O"),
    2: ("S", "D", "K", "A"),
    3: ("S", "P1", "P2", "P2"),
    4: ("W", "G", "G18", "G9"),
    5: ("S", "D", "K", "K"),
    6: ("S", "O", "Q", "M"),
    7: ("S", "A2", "D", "M"),
}
CORE = ["S", "D", "K", "O", "G", "A", "P1", "P2", "W", "G18", "G9"]   # GG palette 0, 0..10
# Sprite colours (src/graphics/gbc_palettes.c gbc_sprite_palettes, palette 0 the player's from the
# icon select menu): colours 1..3 of the 8 CGB sprite palettes (colour 0 is transparent). GG palette
# 1: entry 0 transparent (the sky for background tiles there), 1..3 the player's colours 1..3 (so a
# palette 0 sprite's GB pixels are its GG pixels: the player's frames need no baking), then the
# others; a level's background colours that do not fit GG palette 0 come after them, and if the 16
# are not enough, SPR_MERGE colours share an entry (nearly the same colour on the GG)
SPR_SRC = {
    0: ("", "sSEC", "sPRI", "sK"),     # player: secondary, primary, black outline
    1: ("", "sK", "sGRN", "sW"),       # practice checkpoints, growth portal
    2: ("", "sK", "sCY", "sCY"),       # gravity down (blue pads, orbs, portals)
    3: ("", "sK", "sOR", "sGO"),       # gravity up (yellow), coins
    4: ("", "sK", "sPK", "sPK"),       # ship portal, pink pads / orbs, mini portal
    5: ("", "sK", "sRD", "sRD"),       # ball portal, red pads
    6: ("", "sK", "sOR2", "sCY2"),     # mirror portals, UFO portal (level end: its discs)
    7: ("", "sK", "sLB", "sW"),        # HUD text, collected coins, orb rings
}
SPR_BASE = ["S", "sSEC", "sPRI", "sK", "sW", "sGRN", "sCY", "sOR", "sGO", "sPK", "sRD", "sOR2", "sCY2", "sLB"]
SPR_MERGE = [("sCY2", "sCY"), ("sOR2", "sOR"), ("sLB", "sW")]   # (0,236,240) ~ (0,255,255), ...
QUARTER_PAIRS = ((0, 2), (0, 7), (2, 7), (0, 6))   # tools/compose.py, src/graphics/quarter_pals.c


def quarter_pals(v):
    """CGB palette byte of a cell -> the CGB palette of each of its 4 quarters"""
    if v & 0x81 == 0x81:
        a, b = QUARTER_PAIRS[(v >> 5) & 3]
        mask = (v >> 1) & 15
        return [b if mask >> q & 1 else a for q in range(4)]
    return [v & 7] * 4


def at_index(lst, c):
    """the entry of a [[first column, value], ...] list in force at column c (bg_stream.py shown)"""
    return max(i for i, (first, _) in enumerate(lst) if first <= c or not i)


class Layout:
    """One level's GG palettes: group[p] (GG palette of CGB palette p), idx[p][v] (the colour's
    index in it), pal0 / pal1 (sources by entry)"""
    def __init__(self, name, used):
        """used: {CGB palette: set of colours its tiles show}"""
        self.name = name
        self.pal0 = list(CORE)
        self.pal1 = list(SPR_BASE)          # entry 16: the sky (sprites: transparent), then sprites
        self.merged = {}                    # sprite colour -> the one it shares an entry with
        self.group = {}
        for p in range(8):
            need = {SRC[p][v] for v in used.get(p, ())}
            new = [s for s in dict.fromkeys(SRC[p][v] for v in sorted(used.get(p, ()))) if s not in self.pal0]
            if len(self.pal0) + len(new) <= 16:
                self.pal0 += new
                self.group[p] = 0
            else:
                self.pal1 += [s for s in dict.fromkeys(SRC[p][v] for v in sorted(used.get(p, ())))
                              if s not in self.pal1]
                self.group[p] = 1
            assert need <= set(self.pal1 if self.group[p] else self.pal0)
        for a, b in SPR_MERGE:
            if len(self.pal1) <= 16:
                break
            self.pal1.remove(a)
            self.merged[a] = b
        assert len(self.pal1) <= 16, "%s: GG palette 1 overflows" % name
        self.idx = {}
        for p in range(8):
            pal = self.pal1 if self.group[p] else self.pal0
            self.idx[p] = [pal.index(s) if s in pal else 0 for s in SRC[p]]

    def bake(self, px, p):
        i = self.idx[p]
        return tuple(i[v] for v in px)

    def spr_index(self, p, v):
        """GG palette 1 entry of CGB sprite colour (p, v) (0: transparent)"""
        if not v:
            return 0
        s = SPR_SRC[p][v]
        return self.pal1.index(self.merged.get(s, s))

    def spr_dest(self):
        """[32]: the GG colour RAM entry each CGB sprite colour (p, v) is written to, 0xFF: none
        (colour 0, or another CGB colour of the same source is, or a merged one)"""
        dest, done = [0xFF] * 32, set()
        for p in range(8):
            for v in range(1, 4):
                s = SPR_SRC[p][v]
                if s in self.pal1 and s not in done:
                    dest[p * 4 + v] = 16 + self.pal1.index(s)
                    done.add(s)
        return dest

    def cram_dest(self):
        """[32]: the GG colour RAM entry each CGB colour (p, v) is written to, 0xFF: none (another
        CGB colour of the same source is). One CGB colour per source and GG palette"""
        dest, done = [0xFF] * 32, set()
        for p in range(8):
            for v, s in enumerate(SRC[p]):
                for g, pal in ((0, self.pal0), (1, self.pal1)):
                    if s in pal and (g, s) not in done:
                        dest[p * 4 + v] = pal.index(s) + 16 * g
                        done.add((g, s))
                        break
        return dest


def gg_tile_bytes(px):
    """64 pixels (0..15) -> a GG tile: per row 4 bytes, bit planes 0..3"""
    out = bytearray()
    for y in range(8):
        planes = [0, 0, 0, 0]
        for x in range(8):
            v = px[y * 8 + x]
            for b in range(4):
                planes[b] |= ((v >> b) & 1) << (7 - x)
        out += bytes(planes)
    return bytes(out)


def fd_palettes():
    csrc = (ROOT / "include" / "famidash_metatiles.c").read_text()
    a = csrc.index("famidash_metatile_palettes[FAMIDASH_NUM_METATILES] =")
    return list(map(int, re.findall(r'\d+', csrc[csrc.index("{", a):csrc.index("};", a)])))


FD_PAL = fd_palettes()
PAINT_DONE = set()  # (GG_PAINT_CHECK: tools/gg_paint_check.py)
LAYOUTS = {}        # level -> Layout (filled as write() makes the streams)
STREAMS = {}        # level -> its last Stream (the report)


def is_spin(q):
    return q is not None and len(q) == BS.SPIN_FRAMES


def used_colours(art, name, cols, novel):
    """{CGB palette: colours} of everything the level's background shows (streamed tiles, and the
    fixed ones: parallax, ground strip, saws)"""
    used = {3: {0, 1, 2, 3}, 4: {0, 1, 2, 3}}

    def add(qs, pals):
        for q, p in zip(qs, pals):
            if q is None:
                continue
            for px in (q if is_spin(q) else [q]):
                used.setdefault(p, set()).update(px)
    ids = {m for c in cols for m in c}
    big_saw = any(m in BG.BIG_SAW_PARTS and m not in novel for m in ids)
    for m in ids:
        if m in novel:
            d = novel[m]
            looks = [d["cgb"]] + [q for _, q in d.get("cgb_at") or []]
            pals = [d["pal"]] + [v for _, v in d.get("pal_at") or []]
            for qs in looks:
                for v in pals:
                    add(qs, quarter_pals(v))
        else:
            add(BS.quarters(art, name, m, 1, big_saw), quarter_pals(FD_PAL[m]))
            if m in BG.SAW_METATILES:
                used.setdefault(FD_PAL[m] & 7, set()).update({0, 1, 2, 3})
    return used


def gb_tiles(data):
    """2bpp GB tile bytes -> tiles of 64 pixels (0..3)"""
    out = []
    for t in range(len(data) // 16):
        px = []
        for y in range(8):
            lo, hi = data[t * 16 + y * 2], data[t * 16 + y * 2 + 1]
            px += [((hi >> (7 - x)) & 1) << 1 | ((lo >> (7 - x)) & 1) for x in range(8)]
        out.append(tuple(px))
    return out


def c_bytes(text, name):
    """the bytes of C array `name` (hex or decimal) in text"""
    a = text.index(name)
    body = text[text.index("{", a):text.index("};", a)]
    body = re.sub(r'/\*.*?\*/|//[^\n]*', '', body, flags=re.S)
    return bytes(int(v, 0) for v in re.findall(r'0x[0-9A-Fa-f]+|\d+', body))
