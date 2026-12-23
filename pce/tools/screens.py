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
    d = [sum(([0] * (3 - y) + [1] + [2] * y for _ in "l"), []) for y in range(4)]
    d = [r + [3 if v == 2 else v for v in r[::-1]] for r in d]
    d = [[0] * 4 + r + [0] * 4 for r in d + d[::-1]]
    add("FX_DIAMOND", [[0] * 16] * 4 + d + [[0] * 16] * 4)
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


def icon_colours():
    t = (S.REPO / "src/graphics/icon_catalog.c").read_text()
    return [rgb(*map(int, c)) for c in re.findall(r"RGB8\(\s*(\d+),\s*(\d+),\s*(\d+)\), //", t)]


def fx_colours():
    """sprite palettes 8-11: the particles and text (the game's palettes 0 and 7 stay as they are), LEVEL COMPLETE, discs, text not chosen"""
    return ([0, rgb(20, 48, 6), rgb(176, 226, 64), rgb(104, 178, 28)] + [0] * 12
            + [0, rgb(255, 255, 255), rgb(255, 240, 140), rgb(170, 236, 255)] + [0] * 12
            + [0, rgb(0, 0, 0), rgb(90, 90, 110), rgb(140, 140, 160)] + [0] * 12 + [0] * 16 * 4 + S.turquoise())


# ---------------------------------------------------------------- the menus

BACK = 4                        # the colour behind text on a dark box, in any palette


def double(px):
    return [sum(([v, v] for v in r), []) for r in px for _ in (0, 1)]


def art(name, keep=()):
    """rows of 9-bit colours, None: outside its black outline"""
    im = Image.open(ART / f"{name}.png").convert("RGB")
    w, h = im.size
    px = [[rgb(*im.getpixel((x, y))) for x in range(w)] for y in range(h)]
    todo = [(x, y) for x in range(w) for y in range(h) if x in (0, w - 1) or y in (0, h - 1)]
    while todo:
        x, y = todo.pop()
        if 0 <= x < w and 0 <= y < h and px[y][x] not in (0, None) and px[y][x] not in keep:
            px[y][x] = None
            todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    return px


def pce_dash():
    """the logo of this version: P of POCKETDASH, C and E of LEVEL COMPLETE!, DASH"""
    im = Image.open(ART / "logo.png").convert("RGB")
    old = [[rgb(*im.getpixel((x, y))) for x in range(160)] for y in range(16)]
    hole, black, dark, light = rgb(49, 0, 255), 0, rgb(57, 173, 41), rgb(189, 255, 66)
    g = S.gb_tiles(S.c_array("src/graphics/level_complete_gfx.c", "level_complete_text_tiles"))
    m = S.c_array("src/graphics/level_complete_gfx.c", "level_complete_text_map")[32:]
    word = [sum((g[k][y] if k < len(g) else [0] * 8 for k in m[r * 16:r * 16 + 16]), []) for r in (0, 1) for y in range(8)]
    word = [[(hole, black, light, dark)[v] for v in r] for r in word]
    ends = [x for x in range(1, 160) if old[1][x - 1] == old[1][x] == black]     # (the letters from the E on touch)
    part = lambda px, a, b: [r[a:b] for r in px]
    e = [r[:15] + [r[15] if r[14] != hole else hole] for r in part(word, 103, 119)]     # (without the ! after it)
    letters = part(old, 2, 16), part(word, 0, 15), e, [[hole] * 8] * 16, part(old, ends[-1], 160)
    rows = [sum((q[y] for q in letters), []) for y in range(16)]
    left = (160 - len(rows[0])) // 2
    return [[hole] * left + r + [hole] * (160 - left - len(r)) for r in rows]


def indexed(px, pal):
    """colours -> numbers in the palette `pal` (0: none), which grows"""
    for r in px:
        for c in r:
            if c is not None and c not in pal:
                pal.append(c)
    return [[0 if c is None else pal.index(c) + 1 for c in r] for r in px]


class Tiles:
    def __init__(self):
        self.tiles, self.where = [], {}

    def add(self, px):
        """8 x 8 -> its number"""
        k = tuple(map(tuple, px))
        if k not in self.where:
            self.where[k] = len(self.tiles)
            self.tiles.append(k)
        return self.where[k]

    def picture(self, px):
        """-> (columns, tile numbers)"""
        return len(px[0]) // 8, [self.add([r[x:x + 8] for r in px[y:y + 8]]) for y in range(0, len(px), 8) for x in range(0, len(px[0]), 8)]

    def data(self):
        out = bytearray()
        for t in self.tiles:
            for k in (0, 2):
                for r in t:
                    out += bytes(sum((v >> j & 1) << (7 - i) for i, v in enumerate(r)) for j in (k, k + 1))
        return bytes(out)


# : - < > for the menus' text, after TEXT's glyphs
MORE = [["........", "..111...", "..131...", "..111...", "..131...", "..111...", "........", "........"],
        ["........", "........", ".111111.", ".133331.", ".111111.", "........", "........", "........"],
        ["....11..", "...131..", "..1331..", ".13331..", "..1331..", "...131..", "....11..", "........"],
        ["..11....", "..131...", "..1331..", "..13331.", "..1331..", "..131...", "..11....", "........"]]


def menu(info, songs):
    """info: a dict a level (title, difficulty, extra, save), songs: their titles -> (tiles, sprite patterns, the C tables)"""
    import level_compile as C
    t, h, blocks = Tiles(), "", []
    t.add([[0] * 8] * 8)
    t.add([[BACK] * 8] * 8)

    def words(name, v, kind="u16"):
        nonlocal h
        h += f"static const {kind} {name}[{len(v)}] = {{ {', '.join(map(str, v))} }};\n"
    sky = C.pattern("parallax_preview.png", 64, 48)
    words("t_sky", t.picture([[v + 1 for v in r] for r in sky])[1])
    words("t_ground", t.picture(sum(list(C.ground_rows().values())[:C.GROUND_ROWS], []))[1])
    f = font() + [[[int(c) if c != '.' else 0 for c in r] for r in g] for g in MORE]
    onbox = [[[v or BACK for v in r] for r in q] for q in f]
    words("t_small", [t.add(q) for q in f])
    words("t_box", [t.add(q) for q in onbox])
    orn = []
    for name in ("top", "corner"):
        words("t_" + name, t.picture(double(indexed(art(name), orn)))[1])
    words("t_corner_r", t.picture([r[::-1] for r in double(indexed(art("corner"), orn))])[1])
    low = sum(list(C.ground_rows().values())[:C.GROUND_ROWS], [])     # the level select's ground, the corners on it
    low = [[r[(x + 24) % 64] for x in range(256)] for r in low]
    for y, r in enumerate(double(indexed(art("corner"), orn))):
        for x, v in enumerate(r):
            if v:
                low[y][x] = low[y][255 - x] = v + 6
    words("t_low", t.picture(low)[1])
    px = art("board", keep=[rgb(*p) for _, p in Image.open(ART / "board.png").convert("RGB").getcolors()])
    board = []                              # the hanging board of the settings: corners, edges, chain; its blue is the backdrop
    px = [[None if c == rgb(33, 107, 239) else c for c in r] for r in px]
    words("t_board", t.picture(indexed(px, board))[1])
    words("board_colours", board)
    B, W = BACK, 3                          # the box: round corners, a white line
    q = [[0] * 8 for _ in range(8)]
    for y in range(8):
        for x in range(8):
            d = ((7.5 - x) ** 2 + (7.5 - y) ** 2) ** .5
            q[y][x] = 0 if d > 8 else W if d > 6.6 else B
    top = [[W] * 8] + [[B] * 8] * 7
    left = [[W] + [B] * 7] * 8
    fx_, fy = (lambda p: [r[::-1] for r in p]), (lambda p: p[::-1])
    words("t_frame", [t.add(p) for p in (q, top, fx_(q), left, [[B] * 8] * 8, fx_(left), fy(q), fy(top), fy(fx_(q)))])
    r = [[0 if x < 6 > y and (5.5 - x) ** 2 + (5.5 - y) ** 2 > 36 else B for x in range(8)] for y in range(8)]
    words("t_round", [t.add(p) for p in (r, fx_(r), fy(r), fy(fx_(r)))])     # the level select's box: no line around it
    bars = []                               # a bar: 0-8 of its columns full; then its ends, empty and full
    for n in range(9):
        bars.append([[B] * 8] + [[5 if x < n else B for x in range(8)]] * 6 + [[B] * 8])
    for full in (0, 5):
        e = [[0] * 2 + [B] * 6, [0] + [B] * 2 + [full or B] * 5] + [[B] + [full or B] * 7] * 4
        e = e + [e[1], e[0]]
        bars += [e, fx_(e)]
    words("t_bar", [t.add(p) for p in bars])

    words("t_colour", [t.add([[c + 1] * 8] * 8) for c in range(12)])

    def sprite(name, px):                   # in blocks of 32 x 32
        nonlocal h
        hh, w = -(-len(px) // 32) * 32, -(-len(px[0]) // 32) * 32
        px = [list(r) + [0] * (w - len(r)) for r in px] + [[0] * w] * (hh - len(px))
        h += f"#define {name} {len(blocks) // 4}\n"
        for y in range(0, hh, 32):
            for x in range(0, w, 32):
                blocks.extend(patterns([r[x:x + 32] for r in px[y:y + 32]]))
    logo, but, plain = [], [], [rgb(255, 255, 255), 0]
    l = pce_dash()
    hole = rgb(49, 0, 255)                  # the menu's sky in the letters' holes
    sprite("S_LOGO", indexed([[None if c == hole else c for c in r] for r in l], logo))
    for n in ("play", "icon", "extra", "note", "gear"):
        sprite("S_" + n.upper(), indexed(art(n), but))
    arrow = Image.open(ART / "left.png").convert("RGB")
    ar = [[c if (c := rgb(*arrow.getpixel((x, y)))) in plain else None for x in range(8)] for y in range(32)]
    sprite("S_ARROW", indexed(ar, plain))
    m = ["bbbbbbb", "bwwwwwb", "bwwwwwb", ".bwwwb.", ".bwwwb.", "..bwb..", "...b..."]
    m = [[{".": 0, "b": 2, "w": 1}[c] for c in r] for r in m]
    sprite("S_MARK", double(m))
    sprite("S_MARK_SMALL", m)
    sprite("S_POINT", [[{1: 2, 3: 1}.get(v, 0) for v in r] for r in f[-1]])
    coin = ["..111111..", ".13333331.", "1333223331", "1322222231", "1332222331", "1332222331", "1322332231", "1333333331", ".13333331.", "..111111.."]
    sprite("S_COIN", [[0 if c == "." else int(c) for c in r] for r in coin])
    sprite("S_BACK", indexed(art("back"), but))
    g = [[[(0, 2, 3, 1)[v] for v in r] + [0] * 8 for r in f[k]] + [[0] * 16] * 8 for k in (*range(3, 13), 1, 0)]
    sprite("S_DIGITS", sum(([a + b for a, b in zip(g[k], g[k + 1])] for k in range(0, 12, 2)), []))     # 16 x 16 each: 0-9 %
    d = (S.REPO / "src/graphics/difficulty_faces.h").read_text()
    faces = S.numbers(re.search(r"difficulty_face_cgb_tiles\[10\]\[64\] = \{(.*?)\n\};", d, re.S).group(1))
    pals = re.findall(r"RGB8\((\d+), (\d+), (\d+)\)", d[d.index("difficulty_face_pals"):])
    fp = []
    for k in range(10):
        q = S.gb_tiles(faces[k * 64:k * 64 + 64])
        px = block(q, 2)
        sprite("S_FACE" if not k else "S_", [[v and v + (3 if y > 7 else 0) for v in r] for y, r in enumerate(px)])
        c = [rgb(*map(int, p)) for p in pals[k * 8:k * 8 + 8]]
        fp += c[1:4] + c[5:8]
    h = re.sub(r"#define S_ \d+\n", "", h)
    words("face_colours", fp)

    pad = lambda p: (list(p) + [0] * 16)[:16]
    spr = [pad([0] + logo), pad([0] + but), pad([0] + plain + [446]), S.colours()[48:64], pad([0, 0, rgb(70, 70, 90), rgb(100, 100, 120)])]
    words("menu_sprite_colours", sum(spr, []))
    words("ornament_colours", orn)
    st = (S.REPO / "src/state_new_menu_select.c").read_text()
    st = st[st.index("cgb_level_bg_colors[NUM"):]
    cards = [tuple(map(int, c)) for c in re.findall(r"RGB8\(\s*(\d+),\s*(\d+),\s*(\d+)\)", st[:st.index("};")])]
    words("card_colours", [rgb(*c) for c in cards])
    words("card_dark", [rgb(*(v * 7 // 31 for v in c)) for c in cards])
    words("card_ground", sum((list(C.palettes([[]], [0, 0, 0], [.75 * v for v in c])[18:23]) for c in cards), []))
    import colorsys
    hues = []
    for k in range(48):                     # the main menu's colours go round: three shades of sky, five of ground
        sky = [255 * c for c in colorsys.hsv_to_rgb((k / 48 + .69) % 1, 1, 1)]
        p = C.palettes([[]], sky, [.62 * v for v in sky])
        hues += p[:3] + p[18:23]
    words("menu_hues", hues)

    at = []
    for lv in info:                         # a title: lines of at most 11 letters
        out = [""]
        for w in lv["title"].split():
            if out[-1] and len(out[-1]) + 1 + len(w) > 11:
                out.append("")
            out[-1] = (out[-1] + " " + w).strip()
        at.append('"' + "\\n".join(out) + '"')
    h += f"static const char *const titles[{len(at)}] = {{ {', '.join(at)} }};\n"
    h += f"static const char *const song_titles[{len(songs)}] = {{ {', '.join(chr(34) + s + chr(34) for s in songs)} }};\n"
    # the music test: outline, shade, letters of the title, the chosen part, the other one, the help
    test = [((0, 140, 60), (170, 240, 190)), ((222, 132, 0), (255, 222, 150)), ((74, 82, 123), (165, 173, 206)), ((0, 132, 189), (165, 231, 255))]
    words("test_colours", sum(([rgb(*a), rgb(*b), 511] for a, b in test), []))
    words("difficulty", [lv["difficulty"] for lv in info], "u8")
    h += f"#define MAIN_LEVELS {sum(lv['menu'] == 'Main' for lv in info)}\n"
    o = re.search(r"ICON_ORDER \{(.*?)\}", (S.REPO / "include/icon_catalog.h").read_text()).group(1)
    words("icon_order", o.replace(" ", "").split(","), "u8")
    s = S.Sheet()
    s.patterns = blocks
    return t.data(), s.data(), h
