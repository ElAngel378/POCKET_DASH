"""The Super Game Boy border (the picture around the screen) -> src/graphics/sgb_border_data.h.

  python tools/sgb_border.py [preview.png]      (needs Pillow)

Drawn here: 256 x 224, the game's 160 x 144 at (48, 40); 256 tiles, 3 palettes of 15 colours (colour 0 is
see-through). Below the screen a box with a bar and coins that src/sgb_border.c fills in: its squares have
tiles of their own, the first ones of the second 128, so the map never changes.
"""
import re
import sys
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
K, W, SHINE = (0, 0, 0), (248, 248, 248), (176, 208, 248)   # (SHINE: the light blue in the GBC's numbers)
LIME, GREEN, CYAN, PALE = (128, 248, 0), (32, 144, 24), (0, 208, 248), (120, 240, 248)
YELLOW, ORANGE, NAVY = (248, 216, 0), (248, 152, 0), (0, 16, 64)
LOGO = (184, 248, 64), (64, 160, 24)
TOP, BOTTOM, SHADES = (0, 96, 224), (0, 32, 120), 7
# the box's squares that change: columns, rows; the bar's and a coin's among them
COL0, COLS, ROW0, ROWS = 7, 18, 24, 3
BAR_COL, BAR_COLS, COIN_COL = 8, 10, 18


def q(c):
    return tuple(v & ~7 for v in c)


def c_array(path, name):
    return [int(v, 16) for v in re.findall(r"0x([0-9A-Fa-f]{2})", (ROOT / path).read_text(errors="ignore").split(name)[1])]


font = c_array("src/graphics/Font.c", "FontPusab[]")
coin_tiles = c_array("src/sprites/coin_tiles.h", "coin_tiles_dmg[]")[:64]


def gb_tile(im, b, x, y, cols):
    for j in range(8):
        for i in range(8):
            v = (b[j * 2] >> (7 - i) & 1) | (b[j * 2 + 1] >> (7 - i) & 1) << 1
            if cols[v]:
                im.putpixel((x + i, y + j), q(cols[v]))


def backdrop():
    im = Image.new("RGB", (256, 224))
    shades = [q(tuple(a + (b - a) * k // (SHADES - 1) for a, b in zip(TOP, BOTTOM))) for k in range(SHADES)]
    for y in range(224):
        t = y / 224 * (SHADES - 1)
        for x in range(256):
            th = ((x & 1) * 2 + (y & 1) * 3) % 4 / 4 + .125
            im.putpixel((x, y), shades[min(SHADES - 1, int(t) + (t % 1 > th))])
    d = ImageDraw.Draw(im)
    # the menus' corners, twice as big
    for fx in (0, 1):
        for fy in (0, 1):
            for x0, y0, x1, y1, c in ((0, 0, 17, 17, K), (0, 18, 11, 39, K), (18, 0, 39, 11, K), (0, 40, 7, 57, K), (40, 0, 57, 7, K),
                                      (0, 0, 15, 15, CYAN), (0, 0, 11, 11, PALE), (0, 18, 9, 37, GREEN), (0, 18, 5, 37, LIME),
                                      (18, 0, 37, 9, GREEN), (18, 0, 37, 5, LIME), (0, 40, 5, 55, CYAN), (40, 0, 55, 5, CYAN)):
                xs, ys = sorted(abs(255 * fx - v) for v in (x0, x1)), sorted(abs(223 * fy - v) for v in (y0, y1))
                d.rectangle((xs[0], ys[0], xs[1], ys[1]), fill=c)
    # the frame
    d.rounded_rectangle((41, 33, 214, 190), 7, fill=K)
    d.rounded_rectangle((42, 34, 213, 189), 6, fill=GREEN)
    d.rounded_rectangle((42, 34, 213, 186), 6, fill=LIME)
    d.rounded_rectangle((45, 37, 210, 186), 3, fill=K)
    # the logo: the title's, its greens and outline
    art = Image.open(ROOT / "tools/sgb_art/title.png").convert("RGB")
    for y in range(17):
        for x in range(160):
            r, g, b = art.getpixel((x, y))
            c = LOGO[g <= 180] if g > r + 20 or (g > 150 and r < 220) else K if r < 40 and g < 40 else None
            if c:
                im.putpixel((48 + x, 12 + y), c)
    # the box
    d.rounded_rectangle((58, 192, 197, 216), 8, fill=NAVY, outline=W)
    return im


def box(im, bar=None, coins=None):
    """bar: the two colours of a full one; coins: None, or 1 collected / 0 not"""
    im = im.copy()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((64, 197, 140, 210), 4, fill=K, outline=W)
    if bar:
        d.rectangle((66, 199, 138, 203), fill=bar[0])
        d.rectangle((66, 204, 138, 208), fill=bar[1])
    if coins is not None:
        cols = (None, K, YELLOW, ORANGE) if coins else (None, W, NAVY, NAVY)
        for c in range(3):
            for n, (a, b) in enumerate(((0, 0), (0, 8), (8, 0), (8, 8))):
                gb_tile(im, coin_tiles[n * 16:n * 16 + 16], COIN_COL * 8 + c * 16 + a, 196 + b, cols)
    return im


def square(im, cx, cy):
    return [im.getpixel((cx * 8 + i % 8, cy * 8 + i // 8)) for i in range(64)]


def snes(px, pal):
    n = [pal.index(c) + 1 for c in px]
    row = lambda y, p: sum((n[y * 8 + x] >> p & 1) << 7 - x for x in range(8))
    return bytes(row(y, p) for a in (0, 2) for y in range(8) for p in (a, a + 1))


def flip(px, f):
    return [px[(i % 8 ^ (7 if f & 1 else 0)) + (i // 8 ^ (7 if f & 2 else 0)) * 8] for i in range(64)]


base = backdrop()
empty, lime, gold = box(base), box(base, (LIME, GREEN), 1), box(base, (YELLOW, ORANGE), 0)
dyn = [(x, y) for y in range(ROW0, ROW0 + ROWS) for x in range(COL0, COL0 + COLS)]
# the box's palette first: its colours 1-3 are the digits', as on the GBC (sgb_border.c)
used = {c for im in (empty, lime, gold) for x, y in dyn for c in square(im, x, y)}
pals = [[K, SHINE, W] + sorted(used - {K, W})]
assert len(pals[0]) <= 15
cells = [(x, y) for y in range(28) for x in range(32) if not (6 <= x < 26 and 5 <= y < 23)]
for x, y in sorted(cells, key=lambda c: -len(set(square(empty, *c)))):
    need = set(square(empty, x, y))
    if any(need <= set(p) for p in pals):
        continue
    fits = [p for p in pals if len(need | set(p)) <= 15]
    if fits:
        p = min(fits, key=lambda p: len(need - set(p)))
        p += sorted(need - set(p))
    else:
        pals.append(sorted(need))
assert len(pals) <= 3, len(pals)

# tile 0 see-through; the rest of the first 128, then those after the box's
tiles = {0: bytes(32)}
ids, tmap = {bytes(32): (0, 0)}, [0] * 1024
for i, (x, y) in enumerate(dyn):
    tiles[128 + i] = snes(square(empty, x, y), pals[0])
    tmap[y * 32 + x] = 128 + i | 4 << 10
free = iter([*range(1, 128), *range(128 + len(dyn), 256)])
for x, y in cells:
    if (x, y) in dyn:
        continue
    px = square(empty, x, y)
    p = next(i for i, p in enumerate(pals) if set(px) <= set(p))
    for f in range(4):
        t = snes(flip(px, f), pals[p])
        if t in ids:
            break
    else:
        f, t = 0, snes(px, pals[p])
        ids[t] = (next(free), 0)
        tiles[ids[t][0]] = t
    tmap[y * 32 + x] = ids[t][0] | 4 + p << 10 | f << 14
# The SGB's own program turns the screen off at the last of the 224 lines, the first of this 29th
# row, or a moment late when it is busy: black, so that line looks the same both ways (Mesen)
black = next(free)
tiles[black] = snes([K] * 64, pals[0])
for x in range(32):
    tmap[28 * 32 + x] = black | 4 << 10
chars = b"".join(tiles.get(i, bytes(32)) for i in range(256))
pct = b"".join(v.to_bytes(2, "little") for v in tmap)
for p in (pals + [[]] * 3)[:3]:
    pct += b"".join((r >> 3 | g >> 3 << 5 | b >> 3 << 10).to_bytes(2, "little") for r, g, b in ([K] + p + [K] * 15)[:16])
cut = lambda im, col, n: b"".join(snes(square(im, x, y), pals[0]) for y in range(ROW0, ROW0 + ROWS) for x in range(col, col + n))
glyphs = bytes(font[3 * 16:13 * 16] + font[16:32])


def array(name, data):
    return "static const uint8_t %s[%d] = {\n%s\n};\n" % (name, len(data), "\n".join(
        "    " + " ".join("0x%02X," % b for b in data[i:i + 16]) for i in range(0, len(data), 16)))


o = ["// Generated by tools/sgb_border.py - do not edit\n",
     "#define SBR_COLS %du       // the box's squares: %d rows, tiles 128.. in order\n" % (COLS, ROWS),
     "#define SBR_BAR_COL %du     // the bar's and the first coin's column in them\n" % (BAR_COL - COL0),
     "#define SBR_BAR_COLS %du\n" % BAR_COLS, "#define SBR_COIN_COL %du\n" % (COIN_COL - COL0),
     array("sbr_chars", chars), array("sbr_map", pct), array("sbr_bar_lime", cut(lime, BAR_COL, BAR_COLS)),
     array("sbr_bar_gold", cut(gold, BAR_COL, BAR_COLS)), array("sbr_coin", cut(lime, COIN_COL, 2)),
     array("sbr_no_coin", cut(gold, COIN_COL, 2)), "// 0..9, %\n", array("sbr_digits", glyphs)]
(ROOT / "src/graphics/sgb_border_data.h").write_text("".join(o), newline="\n")
print("sgb border: %d of 256 tiles, palettes of %s colours" % (len(tiles), [len(p) for p in pals]))
if len(sys.argv) > 1:
    lime.save(sys.argv[1])
