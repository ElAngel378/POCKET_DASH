"""Super Game Boy colours of the menus -> src/graphics/sgb_menu_data.h (used by src/sgb_menu.c).

  python tools/sgb_menus.py

An SGB colours the finished picture: each 8x8 square of the screen has one of 4 palettes, the lightest
shade of all four is the same colour. The text's colour (tile colour 3) is made that lightest shade
where the GBC menu has white text on a dark background (the BGP values in src/sgb_menu.c), so the menus
can look like the GBC ones. The palettes (512 at most) and the maps of the squares (45 at most) are
sent to the SGB once, at boot; a menu then picks 4 palettes and a map with one packet.

Run it again after changing the title's rainbow (src/graphics/rainbow.c) or the level select's colours
(src/state_new_menu_select.c).
"""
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


def title(sky):
    """sky (and the buttons' gaps), the ground buttons, the ground"""
    return ([sky, shade(sky, 8), shade(sky, 11), K],
            [sky, (140, 247, 24), shade(sky, 6), K],
            [sky, shade(sky, 12), shade(sky, 6), shade(sky, 3)])


logo = [K, LIME, GREEN, K]                            # (its colour 0: palette 0's)
add("LOGO", logo, half(logo))
add("TITLE", *[p for i in range(64) for p in title(rainbow[i * 2])])
add("TITLE_H", *[half(p) for i in range(32) for p in title(rainbow[i * 4])])
add("BOX", [K, LIME, GREEN, W])                       # the title's help box, on the half bright title

lv = []
for c in levels:
    lv.append([[W, c, (181, 214, 255), K],                                        # background, letters
               [W, c, (181, 214, 255), tuple((v >> 3) * 7 // 31 << 3 for v in c)],  # the level's box
               [W, c, (67, 156, 24), (130, 232, 40)],                             # green: bar, arrow, frame
               [W, c, (10, 80, 120), (0, 190, 253)]])                             # blue: practice bar, info
add("LEVELS", *[p for g in lv for p in g])
add("LEVELS_H", *[half(p) for g in lv for p in g])

SKYBLUE, FRAME, CORNER = [W, (33, 107, 239), W, K], [W, K, (214, 247, 156), (90, 222, 49)], \
    [W, (33, 107, 239), (57, 247, 231), (255, 107, 189)]
both("SETTINGS", SKYBLUE, FRAME, [W, (153, 78, 0), K, (173, 173, 173)], CORNER)
both("EXTRA", SKYBLUE, FRAME, [W, (153, 78, 0), (100, 48, 0), (250, 205, 60)], CORNER)
both("ICON", [W, (140, 140, 140), (90, 90, 90), K], [W, (140, 140, 140), (123, 255, 0), K],
     [W, (140, 140, 140), (41, 41, 41), K], [W, (140, 140, 140), (110, 220, 40), K])
CYAN, AMBER, SLATE, MINT = [W, DARK, (0, 130, 180), (60, 210, 255)], [W, DARK, (210, 140, 20), (255, 225, 40)], \
    [W, DARK, (60, 75, 105), (110, 135, 175)], [W, DARK, (20, 150, 70), (60, 245, 120)]
LOGO_W = [W, DARK, LIME, GREEN]                       # the logo on white text's shades: a white outline
both("MUSIC", CYAN, AMBER, SLATE, MINT)
both("INTRO", CYAN, LOGO_W, SLATE, MINT)
sky = rainbow[77]
PICTURE, GROUND = [W, sky, shade(sky, 8), shade(sky, 11)], [W, W, shade(sky, 12), shade(sky, 6)]
both("CREDITS", PICTURE, GROUND, CYAN, LOGO_W)        # page 0, then the pages with a heading
both("CREDITS_T", PICTURE, GROUND, CYAN, MINT)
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


BUTTONS = [(0, 0, 19, 1), (3, 7, 5, 9), (8, 7, 11, 9), (9, 6, 10, 10), (14, 7, 16, 9)]
credits = re.search(r"cr_pages\[CR_PAGES\]\[CR_ROWS\] = \{(.*?)\n\};", (ROOT / "src/state_menu.c").read_text(), re.S).group(1)
pages = [re.findall(r'"([^"]*)"', l) for l in credits.strip().splitlines()]
maps = {"NONE": atf()}
maps["TITLE"] = atf(*on(1, BUTTONS), (3, 0, 15, 19, 17), *on(2, [(5, 15, 6, 17), (9, 15, 10, 17), (13, 15, 14, 17)]))
maps["BOX"] = atf(*on(1, BUTTONS), (3, 0, 12, 19, 17))
maps["LEVELS"] = atf((1, 3, 4, 16, 9), (2, 3, 12, 16, 12), (3, 3, 14, 16, 14), *on(2, [(5, 0, 14, 0), (1, 1, 3, 2)] + CORNERS),
                     (3, 17, 1, 18, 2))
maps["SETTINGS"] = atf((1, 1, 3, 18, 15), (2, 2, 4, 17, 14), (2, 6, 3, 13, 3), (3, 0, 0, 2, 2), *on(3, CORNERS_T))
maps["WIPE"] = atf((1, 1, 3, 18, 6), (2, 2, 4, 17, 6), (2, 6, 3, 13, 3), (3, 0, 0, 2, 2), (1, 0, 7, 19, 17), (2, 1, 8, 18, 16))
maps["EXTRA"] = atf((1, 1, 3, 18, 15), (2, 2, 4, 17, 14), (2, 4, 3, 15, 3), (3, 0, 0, 2, 2), *on(3, CORNERS_T), (2, 7, 17, 11, 17))
maps["ICON"] = atf((3, 0, 1, 3, 2), *on(3, CORNERS), (1, 8, 1, 11, 4), (2, 2, 5, 17, 13), (2, 3, 14, 16, 17))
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
o.append("static const uint16_t sgb_pals[SGB_PALS * 4u] = {")
o += ["    " + " ".join("0x%04X," % c15(c) for c in p) for p in pals]
o.append("};\nstatic const uint8_t sgb_atfs[SGB_ATFS * 90u] = {")
for n, m in maps.items():
    o.append("    // " + n)
    o += ["    " + " ".join("0x%02X," % b for b in m[i:i + 30]) for i in range(0, 90, 30)]
o.append("};")
OUT.write_text("\n".join(o) + "\n", newline="\n")
print("%s: %d palettes, %d maps" % (OUT.name, len(pals), len(maps)))
