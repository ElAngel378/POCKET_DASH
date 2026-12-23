#!/usr/bin/env python3
"""The game's sprites for the PC Engine: patterns for VRAM and, for each picture, the list of its pieces.

Everything comes from the Game Boy Color version: its tiles, its lists of 8 x 16 sprites for each object
and its 8 sprite palettes (they stay the same here, one each). A picture is put together from those and cut
into 16 x 16 sprites; pieces that are the same, also turned, share a pattern.
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
import build_sprite_tiles as B
from PIL import Image

FX, FY = 1, 2                   # turned left to right, upside down
BASE = 160                      # include/famidash_sprites.h FAMIDASH_SPRITE_TILE_BASE
FRONT = 0x80                    # attribute: in front of the background


def numbers(text):
    text = re.sub(r"//.*|/\*.*?\*/", "", text)
    return [int(x, 0) for x in re.findall(r"0x[0-9A-Fa-f]+|\b\d+\b", text)]


def c_array(path, name):
    t = (REPO / path).read_text()
    m = re.search(r"\b" + name + r"\[[^\]]*\]\s*=\s*\{(.*?)\};", t, re.S)
    return numbers(m.group(1))


def gb_tiles(data):
    """16 bytes a tile -> 8 rows of 8 colours"""
    return [[[(data[t + 2 * y] >> (7 - x) & 1) | (data[t + 2 * y + 1] >> (7 - x) & 1) << 1 for x in range(8)] for y in range(8)]
            for t in range(0, len(data), 16)]


def vram():
    """(bank, tile) -> tile, as famidash_sprite_tiles.c loads them on a Game Boy Color"""
    blob = gb_tiles((REPO / "levels/chr_data/game_art/sprite_tiles.bin").read_bytes())
    out, at = {}, 0
    for cond, bank, first, count, *_ in B.LOADS:
        for i in range(count):
            if cond != B.DMG:
                out[bank, first + i] = blob[at + i]
        at += count
    for i, t in enumerate(gb_tiles(c_array("src/sprites/coin_tiles.h", "coin_tiles_cgb"))):
        out[1, 200 + i] = t
    return out


VRAM = vram()


def picture(items):
    """{(x, y): (colour, palette)} from [(dx, dy, bank, tile, palette, turn)], the first ones on top"""
    out = {}
    for dx, dy, bank, tile, pal, turn in reversed(items):
        pair = VRAM[bank, tile & ~1] + VRAM[bank, tile | 1]
        for y in range(16):
            for x in range(8):
                v = pair[15 - y if turn & FY else y][7 - x if turn & FX else x]
                if v:
                    out[dx + x, dy + y] = v, pal
    return out


class Sheet:
    """patterns of 16 x 16 in the order they are first used"""

    def __init__(self):
        self.patterns, self.where, self.pictures = [], {}, []

    def pattern(self, px):
        """(pattern, turn) of 16 rows of 16 colours"""
        for turn in (0, FX, FY, FX | FY):
            q = tuple(tuple(r[::-1] if turn & FX else r) for r in (px[::-1] if turn & FY else px))
            if q in self.where:
                return self.where[q], turn
        self.where[tuple(map(tuple, px))] = len(self.patterns)
        self.patterns.append(px)
        return len(self.patterns) - 1, 0

    def add(self, pic, grid=None):
        """cuts a picture into pieces [(dx, dy, pattern, palette, turn)] -> its number"""
        pieces = []
        for pal in sorted({p for _, p in pic.values()}):
            at = {k: v for k, (v, p) in pic.items() if p == pal}
            x0, y0 = min(x for x, _ in at), min(y for _, y in at)
            for y in range(y0, max(y for _, y in at) + 1, 16):
                row = [x for x, yy in at if y <= yy < y + 16]
                for x in range(min(row, default=0), max(row, default=-1) + 1, 16):
                    px = [tuple(at.get((x + i, y + j), 0) for i in range(16)) for j in range(16)]
                    if any(map(any, px)):
                        n, turn = self.pattern(px)
                        pieces.append((x, y, n, pal, turn))
        self.pictures.append(pieces)
        return len(self.pictures) - 1

    def data(self):
        out = bytearray()
        for px in self.patterns:
            for k in range(4):
                for r in px:
                    v = sum((c >> k & 1) << (15 - x) for x, c in enumerate(r))
                    out += v.to_bytes(2, "little")
        return bytes(out)


def metasprites():
    """object id -> [(dx, dy, tile, palette, turn)] of famidash_sprite_table"""
    t = (REPO / "src/sprites/famidash_sprites.c").read_text()
    names = {k: int(v) for k, v in re.findall(r"#define ([PM]T_\w+) (\d+)", t)}

    def props(s):
        p, turn = 0, 0
        for w in re.findall(r"\w+", s):
            if w in ("S_FLIPX", "S_FLIPY"):
                turn |= FX if w[-1] == "X" else FY
            elif re.fullmatch(r"P\d", w):
                p = int(w[1])
        return p, turn
    found = {}
    for m in re.finditer(r"const metasprite_t (\w+)\[\] = \{(.*?)METASPR_TERM\s*\};", t, re.S):
        x = y = 0
        items = []
        for dy, dx, tile, pr in re.findall(r"METASPR_ITEM\((-?\d+), (-?\d+), (\w+), ([^)]*)\)", m.group(2)):
            if tile not in names:
                break
            x, y = x + int(dx), y + int(dy)
            items.append((x, y, names[tile], *props(pr)))
        if items:
            found[m.group(1)] = items
    for name, l, r, a, b in re.findall(r"TWO_TILE\((\w+),\s*(\w+), (\w+), ([^,]*),\s*([^)]*)\);", t):
        found[name] = [(0, 0, names[l], *props(a)), (8, 0, names[r], *props(b))]
    for name, pal in re.findall(r"^\s*VERTICAL_PORTAL\((\w+), P(\d)\);", t, re.M):
        body = re.search(r"#define VERTICAL_PORTAL.*?\{(.*?)METASPR_TERM", t, re.S).group(1).replace("palette", "P" + pal)
        x = y = 0
        items = []
        for dy, dx, tile, pr in re.findall(r"METASPR_ITEM\((-?\d+), (-?\d+), (\w+), ([^)]*)\)", body):
            x, y = x + int(dx), y + int(dy)
            items.append((x, y, names[tile], *props(pr)))
        found[name] = items
    for name, pal, flip in re.findall(r"^\s*HORIZ_PORTAL\((\w+), P(\d), (\w+)\);", t, re.M):
        v = FY if flip == "S_FLIPY" else 0
        found[name] = [(8 * i, 0, 36 + 2 * min(i, 5 - i), int(pal), v | (FX if i > 2 else 0)) for i in range(6)]
    table = re.search(r"famidash_sprite_table\[38\] = \{(.*?)\};", t, re.S).group(1)
    return {i: found[n.strip()] for i, n in enumerate(table.replace("\n", " ").split(",")) if n.strip() not in ("0", "")}


def decorations():
    """object id -> [(dx, dy, D number / 2, turn)]"""
    t = (REPO / "src/sprites/famidash_sprites.c").read_text()
    h = (REPO / "include/famidash_sprites.h").read_text()
    d = {k: int(v) for k, v in re.findall(r"#define (D_\w+)\s+(\d+)", h)}
    found = {}
    for name, n, xs, ys, ts, ps in re.findall(
            r"FamidashDeco (\w+) = \{(\d), \d+, \{([^}]*)\}, \{([^}]*)\}, \{([^}]*)\}, \{([^}]*)\}\};", t):
        xs, ys, ts, ps = ([v.strip() for v in s.split(",")] for s in (xs, ys, ts, ps))
        found[name] = [(int(xs[i]), int(ys[i]), d[ts[i]] // 2, (FX if "FLIPX" in ps[i] else 0) | (FY if "FLIPY" in ps[i] else 0))
                       for i in range(int(n))]
    return {int(i): (found[n], n) for i, n in re.findall(r"\[(\d+)\] = &(\w+)", t)}


def deco_sets():
    """pulse state (0 big, 1 between, 2 at rest) -> tile of each D number / 2"""
    t = (REPO / "src/sp_draw.c").read_text()
    h = (REPO / "include/famidash_sprites.h").read_text()
    names = {k: int(v) for k, v in re.findall(r"#define (D_\w+)\s+(\d+)", h)}
    defs = dict(re.findall(r"#define (DT_\w+) (.*)", t))

    def expand(s):
        for _ in range(3):
            s = re.sub(r"DT_\w+", lambda m: defs[m.group(0)], s)
        return [eval(re.sub(r"D_\w+", lambda m: str(names[m.group(0)]), v), {"DB": BASE}) for v in s.split(",")]
    return [expand("%s, %s, %d, %s, DT_CLOUD" % v) for v in
            (("DT_ROD7", "DT_SHAPES_BIG", 250, "DT_GDP_BIG"), ("DT_ROD5", "DT_SHAPES_SMALL", 252, "DT_GDP_SMALL"),
             ("DT_ROD3", "DT_SHAPES_SMALL", 254, "DT_GDP_SMALL"))]


# ---------------------------------------------------------------- shades
# After Geometry Dash Advance (MIT licence, art/GDA-LICENSE.txt): the Game Boy's pictures use colours 1-3 of a palette,
# here come more. WHITE: outlines; for colours 2 and 3 a lighter and a darker one. The first palette is the player's
# (icon_paint in icon.c sets it): colour 2 at 3/4 and at half, colour 1 at 3/4, colour 2 lighter
WHITE, LIGHT, DARK = 4, {2: 5, 3: 7}, {2: 6, 3: 8}
MID_2, HALF_2, MID_1, LIGHT_2 = 5, 6, 7, 8
GDA = {"green": ((88, 255, 96), (0, 248, 56), (0, 200, 0)), "cyan": ((112, 248, 248), (56, 208, 248), (0, 176, 248)),
       "yellow": ((248, 248, 152), (248, 240, 72), (248, 200, 40)), "orange": ((248, 216, 80), (248, 168, 0), (248, 96, 0)),
       "pink": ((248, 160, 248), (248, 112, 248), (248, 32, 248)), "red": ((248, 136, 112), (248, 72, 40), (248, 0, 0)),
       "white": ((255, 255, 255), (255, 255, 255), (190, 200, 235)), "blue": ((215, 235, 255), (180, 215, 255), (130, 170, 230)),
       "turquoise": ((0, 248, 248), (0, 224, 208), (0, 200, 176)), "gold": ((255, 160, 40), (225, 120, 10), (180, 80, 0))}
SHADES = {1: ("green", "white"), 2: ("cyan", "cyan"), 3: ("gold", "yellow"), 4: ("pink", "pink"), 5: ("red", "red"),
          6: ("orange", "turquoise"), 7: ("blue", "white")}

TURQUOISE = 15                  # one more palette


def near(x, y):
    return (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)


def shaded_portal(pic):
    """light above, dark below, a white line around the outside; as large as before + at most 1 pixel a side"""
    main = {k: v for k, v in pic.items() if v[0] in (2, 3)}
    xs, ys = [x for x, _ in pic], [y for _, y in pic]
    x0, x1, y0, y1 = min(xs) - 1, max(xs) + 1, min(ys) - 1, max(ys) + 1
    todo, outside = [(x0, y0)], set()
    while todo:                                         # what is around it, not what is seen through it
        k = todo.pop()
        if k not in outside and k not in main and x0 <= k[0] <= x1 and y0 <= k[1] <= y1:
            outside.add(k)
            todo += near(*k)
    if x1 - x0 + 1 > -(-(x1 - x0 - 1) // 16) * 16:      # (would need one more sprite)
        outside = {k for k in outside if x0 < k[0] < x1}
    if y1 - y0 + 1 > -(-(y1 - y0 - 1) // 16) * 16:
        outside = {k for k in outside if y0 < k[1] < y1}
    big = [y for _, y in main]
    top, high = min(big), max(big) - min(big) + 1
    out = dict(pic)
    for (x, y), (v, p) in main.items():
        d = (y - top) * 3 / high
        out[x, y] = (LIGHT[v] if d < .9 else DARK[v] if d >= 2.1 else v), p
    pal = next(iter(main.values()))[1]
    for k in outside:
        if any(n in main for n in near(*k)):
            out[k] = WHITE, pal
    return out


def art(name):
    im = Image.open(REPO / "pce/art" / f"{name}.png").convert("L")
    return {(x, y): im.getpixel((x, y)) for y in range(im.height) for x in range(im.width) if im.getpixel((x, y))}


def shaded_orb(pic):
    """the glowing ball in its white ring (the sparks stay)"""
    v, p = max(pic.values(), key=list(pic.values()).count)
    out = dict(pic)
    for (x, y), c in art("gda_orb").items():
        if 2 <= x < 14 and 2 <= y < 14:                 # (the ring around it is the level's)
            out[x, y] = {255: WHITE, 85: v, 170: LIGHT[v]}[c], p
    return out


def shaded_pad(pic):
    """the middle glows"""
    out = dict(pic)
    for (x, y), (v, p) in pic.items():
        if v in LIGHT and 4 <= x < 12 and all((n, y) in pic for n in range(4, 12)):
            out[x, y] = LIGHT[v], p
    return out


def shaded_coin(pic):
    """light from above on the left"""
    out = dict(pic)
    for (x, y), (v, p) in pic.items():
        if v in LIGHT:
            d = x + y
            out[x, y] = (LIGHT[v] if d < 11 else DARK[v] if d > 19 else v), p
    return out


def shaded_deco(pic, name):
    if "chain" in name:                                 # Geometry Dash Advance's, fading towards its far end
        a, foot, up = art("gda_chain"), max(y for _, y in pic), name.endswith("up")
        head = min(y for _, y in pic)
        return {(x, head + 31 - y if up else foot - 31 + y): (2 if c > 200 else MID_2 if c > 120 else HALF_2, 0) for (x, y), c in a.items()}
    out = dict(pic)
    if "spike" in name or "cloud" in name:              # darker towards the foot
        up = name[-1] in "24"
        ys = [y for _, y in pic]
        for (x, y), (v, p) in pic.items():
            d = y - min(ys) if up else max(ys) - y
            if v == 2 and (d < 4 or d < 7 and (x + y) & 1):
                out[x, y] = MID_2, p
        return out
    for (x, y), (v, p) in pic.items():
        if v == 1 and (x, y + 1) not in pic:            # the shapes: a darker lower edge
            out[x, y] = MID_1, p
        elif v == 2 and all(pic.get(n, (0,))[0] == 2 for n in near(x, y)):
            out[x, y] = LIGHT_2, p                      # the balls glow
    return out


# how an object's picture is chosen (game.c): the picture number, then
STILL, SPIN4, COIN, PULSE, RING = range(5)      # RING: this one before the player, the next one behind
ANIM_TILES = {10: 234, 12: 234, 13: 234, 14: 234, 20: 234, 21: 234, 11: 238, 5: 238, 6: 242, 37: 246, 4: 246}


def halves(sheet, pic, x):
    """a portal's half before the player, then the one behind"""
    a = sheet.add({k: v for k, v in pic.items() if x(k[0])})
    sheet.add({k: v for k, v in pic.items() if not x(k[0])})
    return RING, a


def objects(sheet):
    """object id -> (kind, first picture)"""
    out = {}
    gb = lambda items: [(x, y, 0, BASE + t, p, f) for x, y, t, p, f in items]
    for i, items in metasprites().items():
        if i in ANIM_TILES:
            l, r = items
            tiles = [(0, BASE + l[2]), (0, BASE + r[2]), (1, ANIM_TILES[i]), (1, ANIM_TILES[i] + 2)]
            shade = shaded_orb if i in (5, 6, 11) else shaded_pad
            n = [sheet.add(shade(picture([(l[0], l[1], *tiles[f], *l[3:]), (r[0], r[1], *tiles[(f + 1) % 4], *r[3:])]))) for f in range(4)]
            out[i] = SPIN4, n[0]
        elif i in (0, 1, 2, 3, 8, 9):
            out[i] = halves(sheet, shaded_portal(picture(gb(items))), lambda x: x >= 8)
        else:
            out[i] = STILL, sheet.add(shaded_portal(picture(gb(items))))
    A, C = 126, 248                                     # mini / growth portal (sp_draw.c draw_oam_mini_portal)
    for i, pal, right in ((24, 4, 0), (25, 1, 8)):
        its = [(x + right, y, 0, t, pal, f) for x, y, t, f in
               ((0, 0, A, 0), (8, 0, C, 0), (-8, 16, C + 2, 0), (0, 16, C + 4, 0), (8, 16, C + 6, 0), (0, 32, A, FY), (8, 32, C, FY))]
        out[i] = halves(sheet, shaded_portal(picture(its)), lambda x: x >= right + 8)
    for pal in (3, 7):                                  # coins: gold, and grey if they are saved already
        for f, (l, r, x) in enumerate(((0, 1, 0), (2, 3, 0), (4, 5, 0), (6, None, 4), (7, 8, 0), (9, 10, 0))):
            n = sheet.add(shaded_coin(picture([(x, 0, 1, 200 + 2 * l, pal, 0)] + ([(8, 0, 1, 200 + 2 * r, pal, 0)] if r is not None else []))))
            if not f and pal == 3:
                out[7] = out[26] = out[27] = COIN, n
    for i, t, pal in ((126, 48, 6), (121, 64, TURQUOISE)):  # mirror portals: the same shape in two palettes
        pic = picture([(8 * k, 16 * row, 0, BASE + t + 2 * k + (8 if row == 1 else 0), pal, FY if row == 2 else 0) for row in range(3) for k in range(4)])
        out[i] = STILL, sheet.add(shaded_portal({k: (min(v, 2), p) for k, (v, p) in pic.items()}))
    sets = deco_sets()
    for i, (items, name) in decorations().items():
        n = [sheet.add(shaded_deco(picture([(x, y, 1, s[d], 0, f) for x, y, d, f in items]), name)) for s in sets]
        out[i] = PULSE, n[0]
    return out


def ring(sheet):
    """the white ring of orbs in levels that have none in the background"""
    return sheet.add(picture([(0, 0, 1, 126, 7, 0), (8, 0, 1, 126, 7, FX)]))


def frames(data):
    """64 bytes a frame: two 8 x 16 halves -> 16 x 16"""
    t = gb_tiles(data)
    return [[tuple(t[i + (y >> 3)][y & 7] + t[i + 2 + (y >> 3)][y & 7]) for y in range(16)] for i in range(0, len(t), 4)]


CUBE, SHIP, BALL, UFO, MINI, SHIP_SPIN, MINI_SPIN, MINI_CUBE = 0, 24, 55, 79, 84, 100, 105, 108    # frames in player()


def player(icon=0):
    """24 cube, 31 ship, 24 ball, 5 UFO, 16 mini, 5 + 3 spin, 12 mini cube pictures"""
    f = frames(c_array("src/graphics/cube_icon_frames.c", "cube_icon_frames"))
    small = c_array("src/graphics/mini_cube_frames.c", "mini_cube_frames")
    m = []
    t = gb_tiles(small[32 * 12 * 32:])         # (the game's own mini cube)
    for k in range(12):
        a, b = t[2 * k], t[2 * k + 1]
        m.append([tuple(r + [0] * 8) for r in a + b])
    return f + m


def planes2(px):
    """rows of 16 colours below 4 -> planes 0 and 1 of a sprite pattern"""
    return b"".join(sum((c >> k & 1) << (15 - x) for x, c in enumerate(r)).to_bytes(2, "little") for k in (0, 1) for r in px)


def icons():
    """-> ([pictures of each icon, 64 bytes each], [half of the spin is enough], mini pictures, mini set of each icon)"""
    own = frames(c_array("src/graphics/cube_icon_frames.c", "cube_icon_frames"))[:24]
    fd = [p for i in range(5) for p in frames(c_array(f"src/graphics/cube_fd_frames_{i}.c", f"cube_fd_frames_{i}"))]
    turn = lambda p: [tuple(r) for r in zip(*p[::-1])]
    out, half = [], []
    for q in [own] + [fd[i:i + 24] for i in range(0, len(fd), 24)]:
        q = [[tuple(r) for r in p] for p in q]
        half.append(all(q[i + 12] == turn(q[i]) for i in range(12)))
        out.append(b"".join(planes2(p) for p in q[:12 if half[-1] else 24]))
    small = gb_tiles(c_array("src/graphics/mini_cube_frames.c", "mini_cube_frames"))[::2]
    minis = b"".join(b"".join(b"".join(bytes([0, sum((c >> k & 1) << (7 - x) for x, c in enumerate(r))]) for r in t) for k in (0, 1)) for t in small)
    return out, half, minis, c_array("src/graphics/mini_cube_icons.c", "mini_of_icon")


def nine(r, g, b):
    q = lambda v: int(v * 7 / 255 + .5)
    return q(g) << 6 | q(r) << 3 | q(b)


def turquoise():
    light, main, dark = (nine(*c) for c in GDA["turquoise"])
    return [0, 0, main, main, 511, light, dark] + [0] * 9


def colours():
    """the 8 sprite palettes as 9-bit colours, 16 each"""
    t = (REPO / "src/graphics/gbc_palettes.c").read_text()
    t = t[t.index("gbc_sprite_palettes[32]"):]
    c = [tuple(map(int, m)) for m in re.findall(r"RGB8\((\d+),\s*(\d+),\s*(\d+)\)", t)[:32]]
    out = []
    for p in range(8):
        a = c[4 * p:4 * p + 4]
        if p:
            two, three = (GDA[n] for n in SHADES[p])
            a = [a[0], a[1], two[1], three[1], (255, 255, 255), two[0], two[2], three[0], three[2]]
        out += [nine(*v) for v in a] + [0] * (16 - len(a))
    return out


if __name__ == "__main__":
    s = Sheet()
    o = objects(s)
    print(len(s.pictures), "pictures", len(s.patterns), "patterns", max(map(len, s.pictures)), "pieces at most", len(player()), "player frames")
    from PIL import Image
    pal = colours() + [0] * 112 + turquoise()
    im = Image.new("RGB", (64 * 16, 64 * 12), (60, 60, 120))
    for n, p in enumerate(s.pictures):
        for x, y, k, c, turn in p:
            for j in range(16):
                for i in range(16):
                    v = s.patterns[k][15 - j if turn & FY else j][15 - i if turn & FX else i]
                    if v:
                        w = pal[c * 16 + v]
                        px = (n % 16 * 64 + 12 + x + i, n // 16 * 64 + 16 + y + j)
                        if px[0] < im.width and px[1] < im.height:
                            im.putpixel(px, ((w >> 3 & 7) * 36, (w >> 6) * 36, (w & 7) * 36))
    im.save(sys.argv[1])
