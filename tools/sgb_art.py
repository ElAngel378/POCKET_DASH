"""Super Game Boy graphics of the title, the level select and the extra levels
-> src/graphics/sgb_title_art.h, src/graphics/sgb_lists_art.h, tools/sgb_art/maps.json (read by
tools/sgb_menus.py).

  python tools/sgb_art.py          (needs Pillow; then run tools/sgb_menus.py)

Drawn after the GBC screens (tools/sgb_art/*.png, 160 x 144) inside what an SGB can show: every 8x8
square of the screen uses one of 4 palettes, and all 4 share their colour 0: black here, the outlines'.
A tile's colour numbers are the palette's (BGP 0xE4). The palettes' colours: tools/sgb_menus.py.
"""
import json
import re
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "tools" / "sgb_art"
K, W = (0, 0, 0), (255, 255, 255)


def dist(a, b):
    return 3 * (a[0] - b[0]) ** 2 + 6 * (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def cell(im, pals, cx, cy, force=None):
    """(palette, 64 colour numbers) of a square: the palette that fits it best"""
    px = [im.getpixel((cx * 8 + i % 8, cy * 8 + i // 8)) for i in range(64)]
    p = min([force] if force is not None else range(4), key=lambda p: sum(min(dist(c, k) for k in pals[p]) for c in px))
    return p, tuple(min(range(4), key=lambda k: dist(c, pals[p][k])) for c in px)


def tile(idx):
    out = []
    for y in range(8):
        r = idx[y * 8:y * 8 + 8]
        out += [sum((v & 1) << 7 - i for i, v in enumerate(r)), sum((v >> 1) << 7 - i for i, v in enumerate(r))]
    return out


class Tiles:
    def __init__(self, slots, fixed=()):
        self.slots, self.of = list(slots), {}
        self.data = []
        for s, t in fixed:
            self.slots.remove(s)
            self.of.setdefault(t, s)
            self.data.append((s, t))

    def add(self, idx):
        idx = tuple(idx)
        if idx not in self.of:
            self.of[idx] = s = self.slots.pop(0)
            self.data.append((s, idx))
        return self.of[idx]


# ------------------------------------------------------------------------------------------ title
SKY, BLK, EDGE, GND = (255, 0, 8), (173, 0, 0), (123, 0, 0), (90, 0, 0)
L1, L2 = (189, 255, 66), (57, 173, 41)
LIME, GRN, YEL, CYA = (140, 247, 24), (24, 140, 16), (255, 247, 0), (0, 247, 255)
TITLE = [[K, SKY, BLK, W], [K, L1, L2, SKY], [K, LIME, GRN, YEL], [K, CYA, GND, YEL]]
a = Image.open(ART / "title.png").convert("RGB")
t = a.copy()
SQUARES = [(24, 48), (64, 96), (112, 136)]             # icon, play, wrench: x; y 56..79
for x in range(160):
    for y in range(40, 96):
        c = a.getpixel((x, y))
        if 56 <= y < 80 and any(l <= x < r for l, r in SQUARES):
            if c in (SKY, BLK, EDGE):
                c = K
            if (y < 62 or y >= 74) and (64 <= x < 72 or 88 <= x < 96):   # play's cyan corners fill their squares
                c = K if x in (64, 95) or y in (56, 79) else CYA
        elif 72 <= x < 88 and (c in (BLK, EDGE) or 48 <= y < 53):   # (and the cursor's tip)
            c = SKY                                    # play's ends: one flat sky colour around them
        t.putpixel((x, y), c)
# play's black lines like the side buttons': two pixels around its cyan corners, one at its arms' ends
# (the upright arm a pixel wider on both sides, to the squares that have its greens; the others start at row 64, the cyan squares have no green)
for y in (*range(53, 64), *range(72, 83)):
    for x, d in ((73, 1), (86, -1)):
        edge = t.getpixel((x + 2 * d, y)) == K and t.getpixel((x + 4 * d, y)) == K    # the arm's end
        t.putpixel((x, y), K)
        if not edge:
            t.putpixel((x + d, y), t.getpixel((x + 2 * d, y)))
for y in (*range(56, 64), *range(72, 80)):
    for x in (*range(64, 73), *range(87, 96)):
        t.putpixel((x, y), CYA if (66 <= x < 72 or 88 <= x < 94) and (58 <= y < 62 or 74 <= y < 78) else K)
for y in range(64, 72):
    for x, d in ((65, 1), (94, -1)):
        t.putpixel((x, y), t.getpixel((x + d, y)))
atf = [[0] * 20 for _ in range(18)]
buttons = {}
for cy in range(6, 11):
    for cx in range(20):
        if cy in (6, 10) and cx in (9, 10):
            buttons[cx, cy] = cell(t, TITLE, cx, cy, 1)
        elif 7 <= cy <= 9 and (3 <= cx <= 5 or 8 <= cx <= 11 or 14 <= cx <= 16):
            buttons[cx, cy] = cell(t, TITLE, cx, cy)
for (cx, cy), (p, _) in buttons.items():
    atf[cy][cx] = p
logo = []
for cy in (0, 1):
    for cx in range(20):
        atf[cy][cx] = 1
        logo.append(cell(a, TITLE, cx, cy, 1)[1])
for cy in (16, 17):
    for cx in range(20):
        # the small buttons (sprites) are cyan and yellow: palette 3. The ground beside them: palette 0, it
        # has the pillars' sky colour (behind the buttons there are none: menu_ground_map_sgb)
        atf[cy][cx] = 3 if cx in (5, 6, 9, 10, 13, 14) else 0
maps = {"TITLE": atf}

# the sky: the parallax blocks, 64 x 48, scrolled by choosing tiles (no SCX: the buttons stay)
src = (ROOT / "src/graphics/bg_parallax_data_0.c").read_text()
nums = [int(v, 16) for v in re.findall(r"0x[0-9A-Fa-f]{2}\b", src[src.index("bg_parallax_phases_0["):])[:768]]
sky = [[0] * 64 for _ in range(48)]
for n in range(48):
    for y in range(8):
        lo, hi = nums[n * 16 + y * 2], nums[n * 16 + y * 2 + 1]
        for x in range(8):
            v = (lo >> 7 - x & 1) | (hi >> 7 - x & 1) << 1
            sky[n // 8 * 8 + y][n % 8 * 8 + x] = 2 if v else 1
# the blocks' right and bottom edges black, as they are darker on GBC
sky = [[0 if v == 2 and 1 in (sky[y][(x + 1) % 64], sky[(y + 1) % 48][x]) else v for x, v in enumerate(r)] for y, r in enumerate(sky)]
bt = Tiles(list(range(49, 101)) + list(range(168, 256)))
flat = bt.add([1] * 64)
assert flat == 49
for c in sorted(buttons):
    bt.add(buttons[c][1])
first_sky = len(bt.data)


def sky_tile(phase, row, col):
    return bt.add(sky[row % 6 * 8 + i // 8][(col * 8 + phase + i % 8) % 64] for i in range(64))


# plain rows: [fine 0..7][row % 6][32]: start at phase >> 3; the buttons' rows 6..10: [phase][row][20]
plain = [sky_tile(f, r, c % 8) for f in range(8) for r in range(6) for c in range(32)]
baked = [bt.of[buttons[c, r][1]] if (c, r) in buttons else sky_tile(p, r, c) for p in range(64) for r in range(6, 11) for c in range(20)]
print("title: %d tiles, %d of the sky" % (len(bt.data), len(bt.data) - first_sky))

# the ground, as on GBC: a bar and pillars (the sky's colour; black at their left), dots in the bottom row.
# Palette 0; behind the small buttons 3, whose colour 2 is the same. A period of 64: an 8 wide pillar, else uniform
ground = []
for k in range(3):
    def px(x, y, pillar):
        """x, y in the tile (the dots stay still on the screen); pillar: from its left edge"""
        if k == 0 and y < 4: return 1 if y else 3
        if k == 2 and (x + y) & 1: return 0
        if 1 <= pillar <= 6: return 1
        return 0 if pillar == 0 or k == 0 and y == 4 else 2
    uniform = [px(i % 8, i // 8, 99) for i in range(64)]
    lefts, rights = [], []
    for o in range(8):
        w = [[px(x, y, x - o if o <= x < o + 8 else 99) for x in range(16)] for y in range(8)]
        lefts.append([v for r in w for v in r[:8]])
        rights.append([v for r in w for v in r[8:]])
    ground += [uniform] + lefts + rights[1:]

# the running icon is cut where the buttons' squares are: [end rows, middle rows][x & 7][column + 1]
solid = [[(c, 6) in buttons for c in range(20)], [(c, 7) in buttons for c in range(20)]]
cut = [sum((1 << 7 - i) for i in range(8) if 0 <= (c - 1) * 8 + off + i < 160 and s[((c - 1) * 8 + off + i) // 8])
       for s in solid for off in range(8) for c in range(21)]

# ---------------------------------------------------------------------------------- level select
LVL, BOX, GRNB, FACE = (0, 0, 255), (0, 0, 57), (84, 216, 0), (60, 170, 255)
ICE = (181, 214, 255)
LEVELS = [[K, LVL, W, GRNB], [K, LVL, W, FACE], [K, (189, 242, 71), (67, 156, 24), LVL], [K, (5, 210, 253), W, LVL]]
im = Image.open(ART / "levels.png").convert("RGB")
im.putdata([{ICE: W, BOX: K}.get(c, c) for c in im.getdata()])


def fill(im, x0, y0, x1, y1, c):
    im.paste(c, (x0, y0, x1 + 1, y1 + 1))


fill(im, 28, 48, 159 - 25, 71, K)                      # the face, the name, the coins: drawn by the game
for x in (8, 144):
    fill(im, x, 56, x + 7, 87, LVL)                    # the arrows (sprites)
# the box's rows have one palette: the box is black, the colour all squares share, so it keeps its
# looks while it slides over them
force = {(x, y): 1 for x in range(20) for y in range(4, 10)}
force.update({(9, 0): 2, (10, 0): 2})
for y in (96, 112):
    fill(im, 0, y, 159, y + 7, LVL)                    # the bars' rows
atf = [[0] * 20 for _ in range(18)]
lt = Tiles(range(0, 0x50), [(0, (1,) * 64), (1, (3,) * 64)])
lt.slots.remove(0x16)
lmap = []
for cy in range(18):
    for cx in range(20):
        f = force.get((cx, cy))
        if f is None and len({im.getpixel((cx * 8 + i % 8, cy * 8 + i // 8)) for i in range(64)}) == 1: f = 0
        if cy == 14: f = 3
        atf[cy][cx], idx = cell(im, LEVELS, cx, cy, f)
        lmap.append(0x16 if 4 <= cy <= 9 and idx == (0,) * 64 else lt.add(idx))
lt.data.append((0x16, (0,) * 64))
maps["LEVELS"] = atf
print("level select: %d tiles" % len(lt.data))

# ------------------------------------------------------------------------------------ extra levels
BLUE, PINK, FL, FG = (33, 107, 239), (255, 107, 189), (214, 247, 156), (90, 222, 49)
BROWN, ORANGE = (156, 74, 0), (214, 123, 24)
EXTRA = [[K, BLUE, W, PINK], [K, W, FL, FG], [K, BROWN, ORANGE, W], [K, (255, 206, 57), (90, 222, 49), BROWN]]
im = Image.open(ART / "extra.png").convert("RGB")
fill(im, 16, 32, 143, 119, BROWN)
fill(im, 56, 136, 111, 143, BLUE)
atf = [[0] * 20 for _ in range(18)]
et = Tiles(range(0, 0x80), [(0, (1,) * 64)])
emap = []
for cy in range(18):
    for cx in range(20):
        inside = 2 <= cx <= 17 and 4 <= cy <= 14
        f = (3 if cx in (3, 4) and cy % 3 != 0 else 2) if inside else None
        if cy == 17 and 7 <= cx <= 13: f = 0
        atf[cy][cx], idx = cell(im, EXTRA, cx, cy, f)
        emap.append(et.add(idx))
maps["EXTRA"] = atf
print("extra levels: %d tiles" % len(et.data))

# ------------------------------------------------------------------------------------------- faces
h = (ROOT / "src/graphics/difficulty_faces.h").read_text()
part = h[h.index("difficulty_face_cgb_tiles["):]
ft = [int(v, 16) for v in re.findall(r"0x[0-9a-fA-F]{2}\b", part)[:640]]
pp = h[h.index("difficulty_face_pals["):]
pp = pp[pp.index("{"):pp.index("};")]
fp = [tuple(map(int, m)) for m in re.findall(r"RGB8?\(\s*(\d+),\s*(\d+),\s*(\d+)\)", pp)]
five = "RGB8(" not in pp
if not fp:
    fp = [tuple((int(v, 16) >> s & 31) * 255 // 31 for s in (0, 5, 10)) for v in re.findall(r"0x[0-9a-fA-F]{4}", pp)]
elif five:
    fp = [tuple(v * 255 // 31 for v in c) for c in fp]
assert len(fp) == 80, len(fp)
faces, colours = [], []
for d in range(10):
    px = []
    for q in range(4):
        for i in range(64):
            lo, hi = ft[d * 64 + q * 16 + i // 8 * 2], ft[d * 64 + q * 16 + i // 8 * 2 + 1]
            v = (lo >> 7 - i % 8 & 1) | (hi >> 7 - i % 8 & 1) << 1
            px.append(fp[d * 8 + (q >> 1) * 4 + v] if v else None)
    solid_px = [c for c in px if c and sum(c) > 200 and min(c) < 200]
    main = max(set(solid_px), key=solid_px.count)
    colours.append(main)
    num = {None: 0}
    idx = [0 if c is None else min((1, 2, 3), key=lambda k: dist(c, (None, main, W, K)[k])) for c in px]
    for q in range(4):
        faces += tile(idx[q * 64:q * 64 + 64])
print("faces:", colours)

# ------------------------------------------------------------------------------------------ output
(ART / "maps.json").write_text(json.dumps({"maps": maps, "faces": colours}) + "\n", newline="\n")


def arr(name, data):
    return "const uint8_t %s[%d] = {\n" % (name, len(data)) + "".join(
        "    " + ",".join("0x%02X" % v for v in data[i:i + 24]) + ",\n" for i in range(0, len(data), 24)) + "};\n"


def runs(ts):
    """(first tile, count, tiles) ..., 0 tiles ends"""
    d = sorted(ts.data)
    out, i = [], 0
    while i < len(d):
        n = 1
        while i + n < len(d) and d[i + n][0] == d[i][0] + n and d[i][0] + n != 128: n += 1
        out += [d[i][0], n]
        for s, idx in d[i:i + n]: out += tile(idx)
        i += n
    return out + [0, 0]




def header(name, what, data, extra=""):
    o = "// Generated by tools/sgb_art.py: do not edit. %s\n" % what
    o += "\n".join(arr(n, d).replace("const uint8_t", "static const uint8_t", 1) for n, d in data.items()) + extra
    (ROOT / "src/graphics" / name).write_text(o, newline="\n")
    print("%s: %d bytes" % (name, sum(map(len, data.values()))))


sky_tiles = sorted(s for s, _ in bt.data[first_sky:])
note = "The SGB's graphics of %s (*_tiles: first BG tile, count, the tiles ..., 0, 0)"
header("sgb_title_art.h", note % "the title",
       {"title_tiles": runs(bt), "title_logo": [b for t_ in logo for b in tile(t_)],
        "title_ground": [b for t_ in ground for b in tile(t_)], "title_plain": plain, "title_baked": baked,
        "title_cut": cut, "title_sky_tiles": sky_tiles + [0]})
header("sgb_lists_art.h", note % "the level select and the extra levels",
       {"levels_tiles": runs(lt), "levels_map": lmap, "extra_tiles": runs(et), "extra_map": emap, "faces": faces})
