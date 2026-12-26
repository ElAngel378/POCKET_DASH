"""The menu's picture (src/menu.s): a level's name in playfield dots, 40 a row, 5 lines each."""
FONT = {
    "A": "### #.# ### #.# #.#", "C": "### #.. #.. #.. ###", "D": "##. #.# #.# #.# ##.", "E": "### #.. ##. #.. ###",
    "H": "#.# #.# ### #.# #.#", "K": "#.# #.# ##. #.# #.#", "M": "#...# ##.## #.#.# #...# #...#", "N": "#..# ##.# #.## #..# #..#",
    "O": "### #.# #.# #.# ###", "P": "### #.# ### #.. #..", "R": "### #.# ##. #.# #.#", "S": "### #.. ### ..# ###",
    "T": "### .#. .#. .#. .#.", "U": "#.# #.# #.# #.# ###", "Y": "#.# #.# .#. .#. .#.", " ": ". . . . .",
    "<": "..# .#. #.. .#. ..#", ">": "#.. .#. ..# .#. #.."}


def text(word, arrows=False):
    """5 rows of 40 dots"""
    lines = [".".join(FONT[c].split()[r] for c in word).center(40, ".") for r in range(5)]
    if arrows:
        lines = ["." + FONT["<"].split()[r] + v[4:36] + FONT[">"].split()[r] + "." for r, v in enumerate(lines)]
    return lines


def regs(line):
    d = [c == "#" for c in line]
    out = []
    for h in (d[:20], d[20:]):
        out += [sum(h[i] << 4 + i for i in range(4)), sum(h[4 + i] << 7 - i for i in range(8)), sum(h[12 + i] << i for i in range(8))]
    return out


def tables(level):
    from build_game import CUBE, CYAN, GREEN, rows
    empty = ["." * 40]
    h = level["sky"]
    one, two = level["name"]
    pic = [(empty[0], 0)]
    pic += [(v, c) for v, c in zip(text("POCKET"), (0x9E, 0x9C, 0x9A, 0x98, 0x96))] + [(empty[0], 0)]
    pic += [(v, c) for v, c in zip(text("DASH"), (0xCE, 0xCC, 0xCA, 0xC8, 0xC6))] + [(v, 0) for v in empty * 2]
    pic += [(v, 0x0E) for v in text(one, True)] + [(empty[0], 0)] + [(v, 0x0E) for v in text(two)] + [(v, 0) for v in empty * 2]
    pic.reverse()                                        # X counts down
    out = f"MROWS = {len(pic)}\nMSKY = {h | 2}\nMGROUND = {h | 6}\nMDARK = {h}\n"
    out += "".join(rows("m" + n, v) for n, v in zip(("P0L", "P1L", "P2L", "P0R", "P1R", "P2R"), zip(*(regs(v) for v, _ in pic))))
    out += rows("mcol", [c for _, c in pic])
    cube = [int(v.replace("#", "1").replace(".", "0") + "0", 2) for v in CUBE][::-1]
    out += rows("mcube", cube) + rows("mtint", [CYAN if 2 <= i < 8 else GREEN for i in range(10)])
    out += rows("mhop", (0, 3, 5, 7, 8, 7, 5, 3))
    out += rows("mfull", (0x3C, 0x7E, 0xFF, 0xE7, 0xDB, 0xDF, 0xDF, 0xDF, 0xDF, 0xDB, 0xE7, 0xFF, 0x7E, 0x3C))
    return out + rows("mring", (0x3C, 0x42, *[0x81] * 10, 0x42, 0x3C))
