"""The four icons: pictures (12 double lines from the top, 8 dots) and their colours. Icon 0 is the square in a square,
the others a face in three colourings."""
import math

GREEN, CYAN = 0xCE, 0xAE
CUBE = ["#######", "#.....#", *["#.###.#"] * 6, "#.....#", "#######"]
UP = ["#######", "#######", "#..#..#", "#..#..#", "#######", "#######", "#.....#", "#.....#", "#######", "#######"]
SIDE = ["#######", "#######", "#.##.##", "#.##.##", "#.#####", "#.#####", "#.##.##", "#.##.##", "#######", "#######"]
FACE = ["########", "########", "#..##..#", "#..##..#", "#..##..#", "########", "########", "#......#", "#......#", "########",
        "########", "########"]
TINTS = [[GREEN] * 3 + [CYAN] * 6 + [GREEN] * 3,
         [0xCE, 0xCE, 0xCE, 0xCC, 0xCC, 0xBC, 0xBC, 0xAC, 0xAC, 0xAC, 0xAA, 0xAA],
         [0xDE, 0xDE, 0xDE, 0xCE, 0xCE, 0xCC, 0xCC, 0xCA, 0xCA, 0xC8, 0xC8, 0xC6],
         [0x1E, 0x1E, 0x1E, 0xAE, 0xAE, 0x1E, 0x1E, 0x1C, 0x1C, 0x1C, 0x1A, 0x1A]]
FLAT = [GREEN] * 4 + [CYAN] * 6 + [GREEN] * 2            # icon 0 on the ground
# the upper nine lines of icon 2's and 3's ship; the others have icon 0's cyan and green
SHIPS = {2: [0xDE] * 5 + [0xCE, 0xCC, 0xCA, 0xC8], 3: [0xAE] * 5 + [0x1E, 0x1E, 0x1C, 0x1A]}
SHIP = ["........", "........", "...###..", "...#.#..", "...###..", "#..###..", "##......", "###.####", "########", ".#######", "..#####.",
        "...##..."]
STEPS = 7                                                # the face: 0, 30 .. 180 degrees; the other half is mirrored


def bits(art):
    return [int(v.replace("#", "1").replace(".", "0"), 2) for v in art]


def flat(art):
    return [0, 0, *(int(v.replace("#", "1").replace(".", "0") + "0", 2) for v in art)]


def turned(degrees, hit):
    """hit(p, q): a place in the straight picture, -1 .. 1, belongs to it"""
    side = .8 + .06 * abs(degrees % 90 - 45) / 45        # as big as the straight one
    a, lines = math.radians(degrees), []
    for yy in range(12):
        b = 0
        for xx in range(8):
            n = 0
            for i in range(6):
                for j in range(6):
                    u, v = ((xx + (i + .5) / 6) / 4 - 1) / side, ((yy + (j + .5) / 6) / 6 - 1) / side
                    n += hit(u * math.cos(a) + v * math.sin(a), v * math.cos(a) - u * math.sin(a))
            b |= (n >= 18) << 7 - xx
        lines.append(b)
    if lines[:3] == [0x10, 0x38, 0x24]:                  # its tips a dot wider: see stella_guess.py
        lines[0] = lines[11] = 0x18
    return lines


def square(degrees):
    if not degrees:
        return flat(CUBE)
    return turned(degrees, lambda p, q: max(abs(p), abs(q)) < .46 or .7 < max(abs(p), abs(q)) < 1)


def face(degrees):
    if degrees % 90 == 0:
        return flat({0: UP, 90: SIDE, 180: UP[::-1]}[degrees])
    return turned(degrees, lambda p, q: max(abs(p), abs(q)) < 1 and FACE[int((q + 1) * 6)][int((p + 1) * 4)] == "#")
