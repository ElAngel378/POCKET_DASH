"""The pictures of the title and the level select (src/menu.s)."""
import icons

FONT = {
    "A": "### #.# ### #.# #.#", "C": "### #.. #.. #.. ###", "D": "##. #.# #.# #.# ##.", "E": "### #.. ##. #.. ###",
    "H": "#.# #.# ### #.# #.#", "I": "### .#. .#. .#. ###", "K": "#.# #.# ##. #.# #.#", "M": "#...# ##.## #.#.# #...# #...#", "N": "#..# ##.# #.## #..# #..#",
    "O": "### #.# #.# #.# ###", "P": "### #.# ### #.. #..", "R": "### #.# ##. #.# #.#", "S": "### #.. ### ..# ###",
    "T": "### .#. .#. .#. .#.", "U": "#.# #.# #.# #.# ###", "Y": "#.# #.# .#. .#. .#.", " ": ". . . . ."}


# the levels' names: 48 dots of the players for a word, letters 7 dots wide, or 6 when there are many
WIDE = {"S": "#######|##.....|#######|.....##|#######", "T": "#######|..###..|..###..|..###..|..###..",
        "E": "#######|##.....|#####..|##.....|#######", "R": "######.|##...##|######.|##..##.|##...##",
        "O": "#######|##...##|##...##|##...##|#######", "D": "######.|##...##|##...##|##...##|######.",
        "A": "#######|##...##|#######|##...##|##...##", "C": "#######|##.....|##.....|##.....|#######",
        "K": "##...##|##..##.|#####..|##..##.|##...##", "Y": "##...##|##...##|.#####.|..###..|..###..", "U": "##...##|##...##|##...##|##...##|#######",
        "P": "#######|##...##|#######|##.....|##.....", "L": "##.....|##.....|##.....|##.....|#######",
        "G": "#######|##.....|##..###|##...##|#######", "I": "####|.##.|.##.|.##.|####"}
NARROW = {"B": "#####.|##..##|#####.|##..##|#####.", "C": "######|##....|##....|##....|######", "K": "##..##|##.##.|####..|##.##.|##..##",
          "O": "######|##..##|##..##|##..##|######", " ": "..|..|..|..|..",
          "M": "#...##|##.###|######|#.#.##|#...##", "A": "######|##..##|######|##..##|##..##",
          "D": "#####.|##..##|##..##|##..##|#####.", "N": "##..##|###.##|######|##.###|##..##",
          "E": "######|##....|#####.|##....|######", "S": "######|##....|######|....##|######"}
JUMP = (0, 4, 7, 10, 12, 14, 15, 16, 16, 15, 14, 12, 10, 7, 4, 2)
RING = "..####..", ".#....#.", "#......#", "#......#", "#......#", ".#....#.", "..####.."
FULL = "..####..", ".######.", "##.##.##", "##.#####", "##.##.##", ".######.", "..####.."
CROSS = [0x3C] * 3 + [0xFF] * 6 + [0x3C] * 3
TRIANGLE = [0, 0, 0x80, 0xE0, 0xF8, 0xFE, 0xFE, 0xF8, 0xE0, 0x80, 0, 0]
CYAN = 0xAC
# playfield patterns: colour (0: the title's tiles), 20 dots; the select's are mirrored
PATTERNS = [(0, "#######.###.###.###."), (0, "#######............."), (0, "###.###.###.#######."), (0, "............#######."),
            (0, "." * 20), *((c, ("#" * n).ljust(20, ".")) for c, n in
                             ((0xC8, 8), (CYAN, 5), (0xC8, 3), (CYAN, 2), (0xC8, 1), (CYAN, 1)))]
TILES = ([0] * 7 + [1] * 2 + [0] * 7 + [4] * 2 + [2] * 7 + [3] * 2 + [2] * 7 + [4] * 2) * 2


def word(t):
    """5 rows of 6 bytes"""
    font = WIDE if len(t) < 7 else NARROW
    lines = [".".join(font[c].split("|")[r] for c in t).center(48, ".") for r in range(5)]
    return [[bits(v[i:i + 8]) for i in range(0, 48, 8)] for v in lines]


def bits(v):
    return int(v.replace("#", "1").replace(".", "0"), 2)


def regs(line):
    d = [c == "#" for c in line]
    out = []
    for h in (d[:20], d[20:]):
        out += [sum(h[i] << 4 + i for i in range(4)), sum(h[4 + i] << 7 - i for i in range(8)), sum(h[12 + i] << i for i in range(8))]
    return out


def tables(levels, rows):
    """everything counts down: the lowest line first; for each level's banks"""
    cubes = [icons.square(a) for a in (0, 30, 60)] + [icons.face(30 * i) for i in range(icons.STEPS)]
    logo = [regs(".".join(FONT[c].split()[r] for c in "ATARIDASH").center(40, ".")) for r in range(4, -1, -1)]
    pats = [regs(v + "." * 20)[:3] for _, v in PATTERNS]
    corner = [c for c in range(5, 11) for _ in range(3)]
    select = corner + [4] * SELECT
    up = lambda pic: [0] * 2 + [bits(v) for v in pic[::-1]] + [0] * 2
    arrow = [1, 1, 2, 3, 3, 4, 3, 3, 2, 1, 1]            # how far it reaches from dot 4
    names = []
    for lv in levels:
        names.append([])
        one, two = (word(w) for w in lv["name"])
        for k in range(6):
            names[-1] += [two[r][k] for r in range(4, -1, -1)] + [one[r][k] for r in range(4, -1, -1)]
    # in the first half: 128 bytes for the cartridge's RAM for each screen
    far = [[("mlogo", [v[k] for k in range(6) for v in logo]), ("mlogoC", (0xC6, 0xC8, 0xCA, 0xCC, 0xCE)), ("mtiles", TILES[:44]),
            ("mbutG1", CROSS), ("mbutC", [0xC6] * 6 + [0xCC] * 6), ("mbutG0", TRIANGLE),
            ("mbutP2", [0x30 if v == 0x3C else 0 for v in CROSS])]]
    data, text = "mdata:\n", ""
    for screen in far:
        n = 0
        for name, v in screen:
            text += f"{name} = SCR + {n}\n"
            data += rows("f" + name, v)
            n += len(v)
        assert n <= 128, n
        data += rows(f"fpad{len(data)}", [0] * (128 - n)) if n < 128 else ""
    data = [data] + [""] * (len(levels) - 1)
    text += f"mnames = SCR\nLEVELS = {len(levels)}\n"
    text += "".join(f"X{k.upper()} = {v}\n" for k, v in X.items())
    text += f"MPATS = {len(PATTERNS)}\nMTOP = {len(select) - 1}\n"
    text += rows("mthird", [i // 3 for i in range(18)]) + "        .assert >mthird = >(mthird + 14), error, \"menu: cubes, page\"\n"
    text += rows("mangle", (f"<(mcubes + {12 * i})" for i in range(len(cubes))))
    text += rows("mskies", [lv["sky"] for lv in levels])
    text += rows("mpatCol", [c for c, _ in PATTERNS])
    text += "".join(rows(f"mpatP{k}", [p[k] for p in pats]) for k in range(3))
    text += rows("mbit", [1 << i for i in range(8)]) + rows("mjump", JUMP + (0,))
    text += rows("mtintAt", (f"<(mtint + {12 * i})" for i in range(4)))
    # (with each level's name, there was room in that bank: what the level select shows)
    more = [("marrow0", [0xE0 & 0xFF << 8 - min(w - 1, 3) if w > 1 else 0 for w in arrow]), ("mring", up(RING)), ("mfull", up(FULL)),
            ("mcoinN", (0, 0, 0, 1, 0, 2, 1, 3)), ("mcrown", (0xF0, 0xF0, 0xB0, 0x90))]
    n = len(names[0])
    for name, v in more:
        text += f"{name} = SCR + {n}\n"
        n += len(v)
    text += f"NAMES = {n}\nMCROWN = 3\n"
    assert n <= 128
    data[2] = "        .align 256\n" + rows("namesAll", [v for k in names for v in k + [w for _, m in more for w in m]])
    x = X["coin"]
    text += rows("mcoinX", (x, x, x + 16, x, x + 32, x, x + 16, x))
    # (last: they need the last page)
    text += "        .align 256\n" + rows("mcubes", [v for c in cubes for v in c[::-1]]) + rows("mship", icons.bits(icons.SHIP)[::-1]) + rows("mtint", [v for t in icons.TINTS for v in t[::-1]])
    text += "        .assert >mcubes = >(mtint + 47), error, \"menu: cubes, page\"\n"
    data[1] = text + rows("mhop", (1, 3, 5, 6, 7, 6, 5, 3))
    return data


def icon_select(rows):
    """src/iconselect.s: tables for bank 11, for bank 10: pictures from the bottom up, all in one page"""
    font = {"I": "### .#. .#. .#. ###", "C": "### #.. #.. #.. ###", "O": "### #.# #.# #.# ###", "N": "#..# ##.# #.## #..# #..#",
            "S": "### #.. ### ..# ###"}
    lines = [regs(("." * 10 + ".".join(font[c].split()[r] for c in "ICONS")).ljust(40, ".")) for r in range(4, -1, -1)]
    assert not any(v[0] | v[5] for v in lines)
    green, cyan = icons.GREEN, icons.CYAN
    face = icons.face(0)
    ships = [[cyan] * 6 + [green] * 6] + [icons.SHIPS[k] + icons.SHIPS[k][-1:] * 3 for k in (2, 3)]
    out = "icons:\n"
    out += rows("isquare", icons.square(0)[::-1]) + rows("iface", face[::-1])
    for k, t in enumerate([icons.FLAT] + icons.TINTS[1:]):
        out += rows(f"itint{k}", t[::-1])
    for k, t in enumerate(ships):
        out += rows(f"iships{k}", t[::-1])
    out += rows("iship", icons.bits(icons.SHIP)[::-1])
    out += "        .assert >(* - 1) = >icons, error, \"iconselect: pictures, page\"\n"
    pictures = (rows("icubeLo", ("<isquare", "<iface", "<iface", "<iface")) + rows("itintLo", (f"<itint{k}" for k in range(4))) +
                rows("ishipLo", ("<iships0", "<iships0", "<iships1", "<iships2")) + rows("idot", (0x80, 0x20, 0x08, 0x02)), out)
    out = ""
    out += rows("itext", [v[k] for k in (1, 2, 3, 4) for v in lines])
    arrow = [0, 0, 1, 1, 2, 3, 3, 4, 3, 3, 2, 1, 1]
    arrow = [0] * 6 + arrow[2:] + [0] * 7
    out += rows("iarrow", [(0xE0 & 0xFF << 8 - min(w - 1, 3) if w > 1 else 0) | (w > 0) for w in arrow])
    widths = (8, 5, 3, 2, 1, 1)
    sides = [regs(("#" * n).ljust(40, ".")) for n in widths]
    out += rows("icorner0", [v[0] for v in sides]) + rows("icorner1", [v[1] for v in sides])
    out += rows("icornerC", [0xC8, CYAN] * 3) + "ITOP = 9\nIREST = 14\n"
    return out, *pictures


SELECT = 18                                              # double lines above the corners
X = {"tri": 84, "cross": 74, "cube": 50, "name": 67, "coin": 70, "hop": 82}   # (`mpos` counts from 10)
