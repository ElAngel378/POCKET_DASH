#!/usr/bin/env python3
"""The GBC's menus for the Neo Geo: ws/tools/menusrc.py makes their files (neogeo/gen/menu/*.c), with what is different here. And
their tiles: the console cannot load any, so every 8 x 8 picture the menus use is in the sprite ROM, twice as big (shrunk to half it is
exact), and found again by a hash of its 16 bytes (neogeo/src/gbc.c). neogeo/art/menu_tiles.bin has those the menus work out while they run
(neogeo/tools/menus.py finds them). Writes gen/menu/, gen/menuart.s, gen/tiles_menu.bin. Usage: python neogeo/tools/menusrc.py"""
import importlib.util
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
NG, GEN = ROOT / "neogeo", ROOT / "neogeo" / "gen"
sys.path[:0] = [str(ROOT / "ws" / "tools"), str(ROOT / "tools")]
_s = importlib.util.spec_from_file_location("menusrc_ws", ROOT / "ws" / "tools" / "menusrc.py")
M = importlib.util.module_from_spec(_s)
_s.loader.exec_module(M)
import looks
import shades
sys.path.insert(0, str(NG / "tools"))
_s = importlib.util.spec_from_file_location("convert_ng", NG / "tools" / "convert.py")
C = importlib.util.module_from_spec(_s)
_s.loader.exec_module(C)
Tiles, quarters, words, longs = C.Tiles, C.quarters, C.words, C.longs

HASH = 8192


def change(f, a, b):
    """in the replacements' new texts"""
    n = 0
    for d in (M.SUBS, M.CUTS):
        for k in (f, "@" + f):
            if k in d:
                new = []
                for t in d[k]:
                    i = 1 if d is M.SUBS else 2
                    n += t[i].count(a)
                    new.append(t[:i] + (t[i].replace(a, b),) + t[i + 1:])
                d[k] = new
    assert n, (f, a)


def sources():
    M.OUT = GEN / "menu"
    change("state_intro.c", '"`WONDERSWAN COLOR",', '"`NEO GEO",')
    change("state_menu.c", '"WONDERSWAN COLOR"', '"NEO GEO"')
    # the card's way out, the runner's and the credits' spikes' ways in: a wider screen
    change("state_new_menu_select.c", "0, 40, 98, 160, -160, -98, -46, -14, -2,", "0, 52, 140, 240, -240, -140, -60, -16, -2,")
    change("state_new_menu_select.c", "0, -40, -98, -160, 160, 98, 46, 14, 2,", "0, -52, -140, -240, 240, 140, 60, 16, 2,")
    change("state_menu.c", "(-49)", "(-97)")
    change("state_menu.c", "mc_x >= 193", "mc_x >= 241")
    change("state_menu.c", "bank = ic->bank; at = ic->at;", "bank = mc_bank + 1u; (void)ic;")
    M.main()


def gb_tile(b):
    """16 bytes -> 8 x 8 of 0..3"""
    a = np.frombuffer(b, np.uint8).reshape(8, 2)
    return np.unpackbits(a[:, 0:1], axis=1) + 2 * np.unpackbits(a[:, 1:2], axis=1)


def hash32(b):
    h = 0
    for i in range(0, 16, 4):
        h = h * 31 + int.from_bytes(b[i:i + 4], "big") & 0xFFFFFFFF
        h = (h << 7 | h >> 25) & 0xFFFFFFFF
    return h


def slot(h):
    return (h ^ h >> 13 ^ h >> 19) & HASH - 1


def over_art(T, word, big):
    """the screens over a level (looks.py): pictures as strips for play.c put_strips, the end's box as doubled 8 x 8 tiles, colours"""
    a = looks.Art()
    looks.pause(a)
    looks.over(a)
    q = [np.array(p, np.uint8).reshape(8, 8) for p in quarters(a.d)]
    d = dict(re.match(r"#define (\w+) (.*)", h).groups() for h in a.h)
    part = lambda n: q[int(d["A_" + n][:-1]):int(d["A_" + n][:-1]) + int(d["N_" + n][:-1])]
    S = []

    def item(name, im, pal):
        h, w = im.shape
        im = np.pad(im, ((0, -h % 16), (0, -w % 16)))
        s = []
        for x in range(0, im.shape[1], 16):
            ts = [im[y:y + 16, x:x + 16] for y in range(0, im.shape[0], 16)]
            y = 0
            while ts and not ts[0].any():
                ts, y = ts[1:], y + 16
            while ts and not ts[-1].any():
                ts = ts[:-1]
            if ts:
                s.append("\t.byte %d, %d\n\t.word %d\n" % (x, y, len(ts)) + longs([word(T.add(v.tobytes()), pal) for v in ts]))
        S.append(".globl %s\n%s: .word %d\n%s" % (name, name, len(s), "".join(s)))

    def grid(p, rows):                  # column by column
        return np.concatenate([np.concatenate(p[i:i + rows], 0) for i in range(0, len(p), rows)], 1)
    PAUSE, NB, LC, PR, FX, BOX = range(8, 14)
    item("ov_paused", grid(part("PAUSED"), 1), PAUSE)
    item("ov_cursor", grid(part("CURSOR"), 1), PAUSE)
    for n in ("MENU", "PLAY", "RESTART", "PRACTICE"):
        item("ov_" + n.lower(), grid(part(n), 4), PAUSE)
    S.append(".globl ov_nb\nov_nb:\n" + longs([word(T.add(grid(part("NB")[i:i + 4], 2).tobytes()), NB) for i in range(0, 24, 4)]))
    for n, pal in (("LEVEL", LC), ("PRACT", PR)):
        m, p, im = [int(x) for x in d["MAP_LC_" + n].split(",")], part("LC_" + n), np.zeros((32, 160), np.uint8)
        for r in range(4):
            for c in range(16):
                k = m[r * 16 + c]
                if k != 255:
                    x = c * 8 + (0 if r >= 2 else 8 if n == "PRACT" else 24)
                    im[r * 8:r * 8 + 8, x:x + 8] = p[k]
        for c in range(10):
            item("ov_%s_%d" % (n.lower(), c), im[:, c * 16:c * 16 + 16], pal)
        S.append(".globl ov_%s\nov_%s: .long %s\n" % (n.lower(), n.lower(), ", ".join("ov_%s_%d" % (n.lower(), c) for c in range(10))))
    f = part("FX")
    S.append(".globl ov_disc\nov_disc:\n" + longs([word(T.add(grid(f[i:i + 4], 2).tobytes()), FX) for i in range(0, 32, 4)]))
    S.append(".globl ov_star\nov_star:\n" + longs([word(T.add(np.pad(grid(f[i:i + 2], 2), ((0, 0), (0, 8))).tobytes()), FX) for i in (32, 34)]))
    S.append(".globl ov_cells\nov_cells:\n" + longs([word(T.add(big(v)), BOX) for v in part("BOX") + part("FONT")]))
    c = [np.array(x, np.uint8).reshape(8, 8) for x in quarters(b"".join(C.W.FIXED))[24:28]]
    S.append(".globl ov_check\nov_check:\n" + longs([word(T.add(grid(c, 2).tobytes()), 1)]))
    cols = []
    for n, first in (("PAUSE", 1), ("NB", 1), ("LC", 1), ("LC_PRACT", 1), ("FX", 4), ("BOX", 1)):
        v = [int(x, 16) for x in d[n + "_COLOURS"].split(", ")]
        v = [x | (x >> 11 & 1) << 14 | (x >> 7 & 1) << 13 | (x >> 3 & 1) << 12 for x in v]
        cols += ([0] * first + v + [0] * 16)[:16]
    S.append(".globl ov_pal\nov_pal:\n" + words(cols))
    (GEN / "over.h").write_text("/* Generated by neogeo/tools/menusrc.py - do not edit */\n#define LC_FONT %s\n#define NB_WIDTH %s\n#define N_BOX %s\n" % (d["LC_FONT"], d["NB_WIDTH"], d["N_BOX"]), newline="\n")
    return S


def main():
    sources()
    seen, order = set(), []
    for p in sorted((GEN / "menu").glob("*.c")):
        t = re.sub(r"//[^\n]*|/\*.*?\*/", "", p.read_text(encoding="utf8"), flags=re.S)
        for m in re.finditer(r"const (?:uint8_t|unsigned char) (\w+)((?:\s*\[[^\]]*\])+)\s*=\s*\{(.*?)\};", t, re.S):
            v = [int(x, 0) for x in re.findall(r"\b0[xX][0-9a-fA-F]+|\b\d+", m[3])]
            if len(v) % 16 or re.search("map|attr|pal", m[1]) or max(v, default=0) > 255:
                continue
            for i in range(0, len(v), 16):
                b = bytes(v[i:i + 16])
                if b not in seen:
                    seen.add(b)
                    order.append(b)
    extra = NG / "art" / "menu_tiles.bin"
    if extra.exists():
        d = extra.read_bytes()
        for i in range(0, len(d), 16):
            if d[i:i + 16] not in seen:
                seen.add(d[i:i + 16])
                order.append(d[i:i + 16])
    base = len((GEN / "tiles.bin").read_bytes()) // 128
    T = Tiles()
    T.all, T.no = [], {}
    big = lambda a: np.repeat(np.repeat(a, 2, 0), 2, 1).astype(np.uint8).tobytes()
    for b in order:                     # two each: a background's (colours 1..4) and a sprite's (0..3)
        a = gb_tile(b)
        T.all += [big(a + 1), big(a)]
    table = [0] * HASH
    hs = [hash32(b) for b in order]
    assert len(set(hs)) == len(hs)
    for i, h in enumerate(hs):
        k = slot(h)
        while table[k]:
            k = k + 1 & HASH - 1
        table[k] = i + 1
    S = [".globl gt_table\ngt_table:\n" + words(table), ".globl gt_hash\ngt_hash:\n" + longs(hs)]
    word = lambda t, pal=0: (t[0] + base & 0xFFFF) << 16 | pal << 8 | (t[0] + base >> 16) << 4 | t[1]

    def pics(d):
        q, out = quarters(d), []
        for i in range(0, len(q), 4):
            a = np.zeros((16, 16), np.uint8)
            for k in range(4):
                a[(k & 1) * 8:(k & 1) * 8 + 8, (k >> 1) * 8:(k >> 1) * 8 + 8] = np.array(q[i + k]).reshape(8, 8)
            out.append(word(T.add(a.tobytes()), 1))
        return out
    icons = looks.icons()
    S.append(".globl ng_icons\nng_icons:\n" + longs([w for d in icons for w in pics(d)]))
    # the title's big buttons, in 16 x 16 tiles
    px = {}
    for n in looks.TB.GRIDS:
        px.update({p: 1 + "123cy".index(c) for p, c in looks.TB.grid_px(n).items()})
    x0, y0, at = min(p[0] for p in px), min(p[1] for p in px), []
    for y in range(y0, max(p[1] for p in px) + 1, 16):
        for x in range(x0, max(p[0] for p in px) + 1, 16):
            t = bytes(px.get((x + i, y + j), 0) for j in range(16) for i in range(16))
            if any(t):
                at.append((x, y, word(T.add(t), 5)))
    S.append(".globl ng_buttons\nng_buttons:\n" + "".join("\t.word %d, %d\n\t.long %d\n" % b for b in at) + "\t.word 0x7000, 0, 0, 0\n")
    # the title's ground: 4 columns of 4 (colours 1..8: ever darker, black, the line)
    g = shades.ground_cells()
    out = []
    for c in range(4):
        for r in range(4):
            a = np.zeros((16, 16), np.uint8)
            for k in range(4):
                a[(k >> 1) * 8:(k >> 1) * 8 + 8, (k & 1) * 8:(k & 1) * 8 + 8] = np.array(g[r][c][k]).reshape(8, 8)
            out.append(word(T.add(a.tobytes()), 4))
    S.append(".globl ng_ground\nng_ground:\n" + longs(out))
    S += over_art(T, word, big)
    head = "/* Generated by neogeo/tools/menusrc.py - do not edit */\n"
    (GEN / "menuart.s").write_text(head + "\t.section .rodata\n\t.balign 4\n" + "\t.balign 2\n".join(S), newline="\n")
    (GEN / "menuart.h").write_text(head + "#define GT_BASE %dul\n#define GT_HASH %du\n#define ICONS %du\n" % (base, HASH, len(icons)), newline="\n")
    (GEN / "tiles_menu.bin").write_bytes(T.rom())
    print("menus: %d Game Boy tiles, %d tiles in all" % (len(order), len(T.all)))


if __name__ == "__main__":
    main()
