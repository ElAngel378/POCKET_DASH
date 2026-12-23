#!/usr/bin/env python3
"""Which of Geometry Dash Advance's pieces (MIT licence, ws/art/GDA-LICENSE.txt) belongs to each picture of 16 x 16 our levels show: what
GDA has at the same place of its version of the level, most often and best alike. Writes ws/art/gda_pieces.bin, which convert.py (shades.py)
reads; only needed again when the levels' art changes. python ws/tools/gda_pairs.py [GDA's folder]"""
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

G = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[3] / "geometry_dash_advance")
PALS = {"LBG_PAL": 2, "COL1_PAL": 3, "COL2_PAL": 4, "COL3_PAL": 5, "COL4_PAL": 6, "PLAYER_PAL": 7}


def pieces():
    """GDA's metatiles, 16 x 16: colour | palette << 4"""
    t = (G / "src/metatiles.c").read_text()
    d = np.frombuffer((G / "graphics/tileset.chr").read_bytes(), np.uint8)
    d = np.stack([d & 15, d >> 4], 1).reshape(-1, 8, 8)
    out = []
    for m in re.finditer(r'^\s*Metatile\("([^"]*)",((?:\s*TILE\([^)]*\)\s*,){4})', t, re.M):
        a = np.zeros((16, 16), np.uint8)
        for i, q in enumerate(re.findall(r"TILE\(([^)]*)\)", m[2])):
            n, p, h, v = (s.strip() for s in q.split(","))
            x = d[int(n, 0) % len(d)]
            x = x[:, ::-1] if h != "0" else x
            x = x[::-1] if v != "0" else x
            y0, x0 = (i >> 1) * 8, (i & 1) * 8
            a[y0:y0 + 8, x0:x0 + 8] = x | (PALS[p] if p in PALS else int(p, 0)) << 4
        out.append(a)
    return np.stack(out)


def level(n, last):
    out = []
    t = (G / "levels" / (n + ".tmx")).read_text(encoding="utf8")
    for l in ("l1", "l2"):
        m = re.search(r'<layer [^>]*name="%s" width="(\d+)" height="(\d+)"[^>]*>.*?<data encoding="csv">(.*?)</data>' % l, t, re.S)
        v = np.array([int(v) & 0xFFFFFFF for v in m[3].replace("\n", "").split(",") if v]).reshape(int(m[2]), int(m[1])) - 1
        out.append(np.clip(v, 0, last))
    return out


def ours(n):
    import convert as C
    import shades
    raw = (C.ROOT / "levels/level_data" / (n + ".bin")).read_bytes()
    cols = [list(raw[i:i + 64]) for i in range(0, len(raw), 64)]
    novel = {int(k): v for k, v in json.loads((C.ROOT / "levels/level_data" / (n + "_novel.json")).read_text()).items()}
    cells = C.Background(n, cols, novel).cells
    return n, [[shades.look(cells[c][r]) if cols[c][r] else None for r in range(64)] for c in range(len(cols))]


def main():
    import convert as C
    import shades
    V = pieces()
    edge = ((V & 15) == 11).reshape(len(V), -1).sum(1)
    names = [f.stem[:-6] for f in sorted((C.ROOT / "levels/level_data").glob("*_novel.json"))]
    names = [n for n in names if not n.startswith("test") and (G / "levels" / (n + ".tmx")).exists()]
    with ProcessPoolExecutor(5) as ex:
        levels = list(ex.map(ours, names))
    vote, size = defaultdict(Counter), Counter()
    for n, o in levels:
        l1, l2 = level(n, len(V) - 1)
        h, w = l1.shape
        mine = np.array([[0 if a is None else int(np.isin(a, (3, 8)).sum()) for a in col] for col in o]).T
        its = np.maximum(edge[l1], edge[l2])

        def score(dx, dy):
            g, a = np.zeros_like(mine), 64 - h + dy
            r0, r1, c0, c1 = max(0, a), min(64, a + h), max(0, dx), min(g.shape[1], w + dx)
            g[r0:r1, c0:c1] = its[r0 - a:r1 - a, c0 - dx:c1 - dx]
            return int(np.minimum(g, mine).sum()) - int(abs(g - mine).sum()) // 4
        _, dx, dy = max((score(x, y), x, y) for x in range(-12, 13) for y in range(-12, 13))
        print(n, "shifted by", dx, dy)
        for c, col in enumerate(o):
            for r, a in enumerate(col):
                x, y = c - dx, r - (64 - h + dy)
                if a is not None and a.any():
                    size[a.tobytes()] += 1
                    if 0 <= x < w and 0 <= y < h:
                        vote[a.tobytes()][int(l1[y, x]), int(l2[y, x])] += 1
    out, got, few = b"", 0, Counter()
    for k, c in vote.items():
        a, best = np.frombuffer(k, np.uint8).reshape(16, 16), (0, None)
        for (g1, g2), n in c.most_common(12):
            b = np.where(V[g1] & 15, V[g1], V[g2])
            q = shades.alike(a, b)
            if q and q + .1 * n / size[k] > best[0]:
                best = q + .1 * n / size[k], b
        if best[0]:
            b = best[1] & 15
            got += size[k]
            out += hashlib.md5(k).digest() + (b.reshape(-1)[::2] | b.reshape(-1)[1::2] << 4).tobytes()
        else:
            few[k] = size[k]
    (shades.ART / "gda_pieces.bin").write_bytes(out)
    print("%d pictures have one of %d, %d%% of the cells" % (len(out) // 144, len(size), 100 * got // sum(size.values())))
    return few


if __name__ == "__main__":
    main()
