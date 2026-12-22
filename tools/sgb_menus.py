"""Super Game Boy colours of the menus -> src/graphics/sgb_menu_data.h (used by src/sgb_menu.c).

  python tools/sgb_menus.py

An SGB colours the finished picture: each 8x8 square of the screen has one of 4 palettes, the lightest
shade of all four is the same colour. The text's colour (tile colour 3) is made that lightest shade
where the GBC menu has white text on a dark background (the BGP values in src/sgb_menu.c), so the menus
can look like the GBC ones. The palettes (512 at most) and the maps of the squares (45 at most) are
sent to the SGB once, at boot; a menu then picks 4 palettes and a map with one packet.

Run by make after changes in the title's rainbow (src/graphics/rainbow.c), the level select's colours
(src/state_new_menu_select.c) or the levels' difficulties (src/assets.c).

The title, the level select and the extra levels have their own graphics, with black as the shared
colour: tools/sgb_art.py (its maps of the squares and the faces' colours: tools/sgb_art/maps.json).
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "graphics" / "sgb_menu_data.h"

W = (255, 255, 255)
K = (0, 0, 0)
LIME, GREEN = (185, 250, 70), (60, 175, 40)
DARK = (15, 20, 35)                                   # the music menu's and the splash's background


def c15(c):
    return (c[0] >> 3) | (c[1] >> 3) << 5 | (c[2] >> 3) << 10


def rgb(v):
    return tuple((v >> s & 31) << 3 for s in (0, 5, 10))


def shade(c, f):                                      # rainbow.c shade(): sixteenths
    return tuple(((v >> 3) * f >> 4) << 3 for v in c)


def half(pal):
    return [tuple(((v >> 3) >> 1) << 3 for v in c) for c in pal]


rainbow = [rgb(int(m, 16)) for m in re.findall(r"^    \{ (0x[0-9A-F]+),", (ROOT / "src/graphics/rainbow.c").read_text(), re.M)]
assert len(rainbow) == 128
src = (ROOT / "src/state_new_menu_select.c").read_text()
levels = [tuple(map(int, m)) for m in re.findall(
    r"RGB8\(\s*(\d+),\s*(\d+),\s*(\d+)\)", src[src.index("cgb_level_bg_colors["):].split("};")[0])]

pals, names = [], {}


def add(name, *group):
    names[name] = len(pals)
    pals.extend(group)


def both(name, *group):                               # a menu's 4 palettes, then the same at half brightness
    assert len(group) == 4
    add(name, *group, *[half(p) for p in group])


add("BLACK", [K] * 4)


art = json.loads((ROOT / "tools/sgb_art/maps.json").read_text())
faces = [tuple(c) for c in art["faces"]]              # by difficulty


def title(sky):
    """the sky, the logo, play's corners, the ground and its buttons (the big ones': BTN)"""
    return ([K, sky, shade(sky, 11), W],
            [K, (189, 255, 66), (57, 173, 41), sky],
            [K, (0, 247, 255), shade(sky, 11), (255, 247, 0)])


btn = [K, (140, 247, 24), (24, 140, 16), (255, 247, 0)]
add("BTN", btn, half(btn))
add("TITLE", *[p for i in range(64) for p in title(rainbow[i * 2])])
add("TITLE_H", *[half(p) for i in range(32) for p in title(rainbow[i * 4])])
add("BOX", [K, LIME, GREEN, W])                       # the title's help box, on the half bright title

lv = []
diff = [int(v) for v in re.findall(r"^  (\d+)u, // level_", (ROOT / "src/assets.c").read_text().split("level_difficulty[] = {")[1].split("};")[0], re.M)]
for n, c in enumerate(levels):
    face = faces[diff[n]]
    lv.append([[K, c, W, (84, 216, 0)],                                           # background, letters, normal bar
               [K, c, W, face],                                                   # the level's box (black) and around it
               [K, (189, 242, 71), (67, 156, 24), c],                             # green: arrow, frame
               [K, (5, 210, 253), W, c]])                                         # blue: practice bar, info
add("LEVELS", *[p for g in lv for p in g])
add("LEVELS_H", *[half(p) for g in lv for p in g])

SKYBLUE, FRAME, CORNER = [W, (33, 107, 239), W, K], [W, K, (214, 247, 156), (90, 222, 49)], \
    [W, (33, 107, 239), (57, 247, 231), (255, 107, 189)]
both("SETTINGS", SKYBLUE, FRAME, [W, (153, 78, 0), K, (173, 173, 173)], CORNER)
EX = [K, (33, 107, 239), W, (255, 107, 189)], [K, W, (214, 247, 156), (90, 222, 49)], [K, (156, 74, 0), (214, 123, 24), W]
add("EXTRA", *EX, *[half(p) for p in EX])
# the faces of the extra levels on the screen share 2 colours: a palette for each pair of classes
CLASS = [0, 1, 2, 0, 3, 4, 5, 5, 0, 4]                # by difficulty: yellow, blue, green, orange, purple, red
TONES = [(255, 206, 57), (60, 205, 255), (90, 222, 49), (245, 140, 40), (215, 100, 225), (235, 70, 60)]
PAIRS = [(i, j) for i in range(6) for j in range(i + 1, 6)]
pair = [[K, TONES[i], TONES[j], (156, 74, 0)] for i, j in PAIRS]
add("PAIRS", *pair, *[half(p) for p in pair])
# the icon kit: black is the shared colour. The greys; then by player 1's colour c: the cube, the arrow and
# the corners (ICON_P + c); three colours of the row from c on (ICON_T + c), the row shows c in its middle
PAGE = (140, 140, 140)
greys = [K, W, PAGE, (41, 41, 41)]
swatch = [tuple(map(int, m)) for m in re.findall(r"^    RGB8\(\s*(\d+),\s*(\d+),\s*(\d+)\)", (ROOT / "src/graphics/icon_catalog.c").read_text(), re.M)]
add("ICON", greys, half(greys))
add("ICON_P", *[[K, W, PAGE, c] for c in swatch])
add("ICON_T", *[[K] + [swatch[(i + j) % len(swatch)] for j in range(3)] for i in range(len(swatch))])
CYAN, AMBER, SLATE, MINT = [W, DARK, (0, 130, 180), (60, 210, 255)], [W, DARK, (210, 140, 20), (255, 225, 40)], \
    [W, DARK, (60, 75, 105), (110, 135, 175)], [W, DARK, (20, 150, 70), (60, 245, 120)]
LOGO_W = [W, DARK, LIME, GREEN]                       # the logo on white text's shades: a white outline
both("MUSIC", CYAN, AMBER, SLATE, MINT)
both("INTRO", CYAN, LOGO_W, SLATE, MINT)
sky = rainbow[77]
PICTURE, GROUND = [W, sky, shade(sky, 8), shade(sky, 11)], [W, W, shade(sky, 12), shade(sky, 6)]
both("CREDITS", PICTURE, GROUND, CYAN, LOGO_W)        # page 0, then the pages with a heading
add("CREDITS_T", MINT, half(MINT))                    # (those pages: instead of the logo's)
both("HOWTO", [W, sky, (150, 200, 255), K], GROUND, [W, (153, 78, 0), K, (173, 173, 173)], MINT)
assert len(pals) <= 512, len(pals)

CORNERS = [(0, 15, 2, 17), (17, 15, 19, 17)]
CORNERS_T = [(0, 15, 0, 15), (19, 15, 19, 15), (0, 16, 2, 17), (17, 16, 19, 17)]   # beside the hanging table


def atf(*regions):
    """regions: (palette, x0, y0, x1, y1), the later ones on top"""
    cell = [[0] * 20 for _ in range(18)]
    for p, x0, y0, x1, y1 in regions:
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                cell[y][x] = p
    out = []
    for row in cell:
        for x in range(0, 20, 4):
            out.append(row[x] << 6 | row[x + 1] << 4 | row[x + 2] << 2 | row[x + 3])
    return out


def on(p, rects):
    return [(p,) + r for r in rects]


credits = re.search(r"cr_pages\[CR_PAGES\]\[CR_ROWS\] = \{(.*?)\n\};", (ROOT / "src/state_menu.c").read_text(), re.S).group(1)
pages = [re.findall(r'"([^"]*)"', l) for l in credits.strip().splitlines()]
maps = {"NONE": atf()}


def cells(rows):
    return atf(*[(p, x, y, x, y) for y, row in enumerate(rows) for x, p in enumerate(row)])


maps["TITLE"] = cells(art["maps"]["TITLE"])
# the help box in palette 3: play's cyan corners in the buttons' green for that time
maps["BOX"] = cells([[3] * 20 if y >= 12 else [2 if p == 3 else p for p in row] for y, row in enumerate(art["maps"]["TITLE"])])
maps["LEVELS"] = cells(art["maps"]["LEVELS"])
maps["SETTINGS"] = atf((1, 1, 3, 18, 15), (2, 2, 4, 17, 14), (2, 6, 3, 13, 3), (3, 0, 0, 2, 2), *on(3, CORNERS_T))
maps["WIPE"] = atf((1, 1, 3, 18, 6), (2, 2, 4, 17, 6), (2, 6, 3, 13, 3), (3, 0, 0, 2, 2), (1, 0, 7, 19, 17), (2, 1, 8, 18, 16))
maps["EXTRA"] = cells(art["maps"]["EXTRA"])
maps["ICON"] = atf((1, 0, 1, 3, 2), (1, 0, 15, 1, 17), (1, 18, 15, 19, 17), (1, 8, 1, 11, 4), (2, 7, 15, 9, 15), (1, 10, 15, 10, 15), (3, 11, 15, 13, 15))
maps["MUSIC0"] = atf((3, 0, 0, 19, 1), (1, 0, 3, 19, 7), (2, 0, 9, 19, 11))
maps["MUSIC1"] = atf((3, 0, 0, 19, 1), (2, 0, 3, 19, 7), (1, 0, 9, 19, 11))
maps["INTRO"] = atf((1, 0, 2, 19, 3), (2, 0, 5, 19, 8), (3, 0, 10, 19, 10))
maps["HOWTO"] = atf((2, 0, 0, 19, 7), (1, 0, 15, 19, 17))
for n, page in enumerate(pages):
    regs = [(2, 0, 0, 19, 7), (1, 0, 15, 19, 17)]
    for r, text in enumerate(page):
        if text[:1] in "~^" and text:
            regs.append((3, 0, r, 19, r))
        elif text == "@":
            regs.append((3, 0, r, 19, r + 1))
    maps["CREDITS%d" % n] = atf(*regs)
assert len(maps) <= 45

o = ["// tools/sgb_menus.py: the menus' Super Game Boy palettes and maps of the screen's squares",
     "#define SGB_PALS %du" % len(pals), "#define SGB_ATFS %du" % len(maps), "#define SGB_LEVEL_COLOURS %du" % len(levels)]
o += ["#define SP_%s %du" % i for i in names.items()]
o += ["#define SA_%s %du" % (n, i) for i, n in enumerate(maps)]
o.append("#define SGB_SWATCHES %du" % len(swatch))
o.append("#define SGB_PAIRS %du" % len(PAIRS))
o.append("static const uint8_t face_class[%d] = { %s };" % (len(CLASS), ", ".join(map(str, CLASS))))
o.append("static const uint8_t face_pairs[SGB_PAIRS][2] = { %s };" % ", ".join("{ %d, %d }" % p for p in PAIRS))
o.append("// how far two classes are from each other")
far = [[min(60, sum(abs(x - y) for x, y in zip(a, b)) // 12) for b in TONES] for a in TONES]
o.append("static const uint8_t class_far[%d][%d] = { %s };" % (len(TONES), len(TONES), ", ".join("{ %s }" % ", ".join(map(str, r)) for r in far)))
o.append("static const uint16_t sgb_pals[SGB_PALS * 4u] = {")
o += ["    " + " ".join("0x%04X," % c15(c) for c in p) for p in pals]
o.append("};\nstatic const uint8_t sgb_atfs[SGB_ATFS * 90u] = {")
for n, m in maps.items():
    o.append("    // " + n)
    o += ["    " + " ".join("0x%02X," % b for b in m[i:i + 30]) for i in range(0, 90, 30)]
o.append("};")
OUT.write_text("\n".join(o) + "\n", newline="\n")
print("%s: %d palettes, %d maps" % (OUT.name, len(pals), len(maps)))
