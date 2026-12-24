"""The Master System's 64 colours for the others: Famidash's (NES) by hand, any other by the closest to the eye"""
from functools import lru_cache

# by NES colour: red, green, blue 0..3 (rows: dark to light; two neighbours stay two colours where they can)
NES = [tuple(map(int, v)) for v in """
111 012 002 102 101 101 100 100 000 010 010 010 011 000 000 000
222 013 113 103 202 201 200 210 110 120 020 021 022 000 000 000
333 123 223 213 313 312 311 320 220 230 130 132 133 111 000 000
333 233 223 323 323 323 322 332 332 232 232 232 233 222 000 000""".split()]


def darker(c):
    """Famidash's one shade darker"""
    c &= 63
    return c - 16 if c >= 16 and c & 15 < 13 or c in (0x2D, 0x3D) else 0x0F


def dark_of(c):
    """... that is another colour here too"""
    d = darker(c)
    while NES[d] == NES[c & 63] and d != 0x0F:
        d = darker(d)
    return d


def step(c):
    """one step darker of the console's own: each channel. Not black while a darker colour is left"""
    d = tuple(max(0, v - 1) for v in c)
    if d == (0, 0, 0) and sum(c) > 1:
        return (0, 0, 1) if c[2] else (1, 0, 0) if c[0] else (0, 0, 0)      # (grey, purple, teal; brown)
    return d


BLACK = (0, 0, 0)


def pattern(sky, strong=0):
    """the background's bricks on the sky (0..3 a channel): shadow, body. strong: BG MODE B"""
    return BLACK, step(step(sky)) if strong else step(sky)


def ground(c):
    """the ground's pillars, fill, shadow. Its fill is not black as long as the colour is not: the borders are"""
    d = step(c)
    return (d, c, BLACK) if d == BLACK else (c, d, BLACK)


def nes_of(v):
    """the console's byte -> a NES colour that gives it, or the closest one"""
    c = (v & 3, v >> 2 & 3, v >> 4 & 3)
    return min((i for i in range(64) if i & 15 < 14), key=lambda i: (sum((a - b) ** 2 for a, b in zip(NES[i], c)), i & 15 == 13))


def lab(c):                                     # OKLab, from 0..1 a channel
    r, g, b = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c]
    l, m, s = [v ** (1 / 3) for v in (.4122214708 * r + .5363325363 * g + .0514459929 * b,
                                      .2119034982 * r + .6806995451 * g + .1073969566 * b,
                                      .0883024619 * r + .2817188376 * g + .6299787005 * b)]
    return (.2104542553 * l + .793617785 * m - .0040720468 * s, 1.9779984951 * l - 2.428592205 * m + .4505937099 * s,
            .0259040371 * l + .7827717662 * m - .808675766 * s)


ALL = [((r, g, b), lab((r / 3, g / 3, b / 3))) for b in range(4) for g in range(4) for r in range(4)]


@lru_cache(None)
def nearest(r, g, b):
    """0..1 a channel -> 0..3: closest, the hue before the brightness (else teal turns grey)"""
    L, A, B = lab((r, g, b))
    ch = (A * A + B * B) ** .5

    def d(e):
        l, a, q = e[1]
        c = (a * a + q * q) ** .5
        return .5 * (L - l) ** 2 + (A - a) ** 2 + (B - q) ** 2 + (max(0, ch - c) ** 2 if ch > .04 else 0)
    return min(ALL, key=d)[0]


def table():
    """by Game Gear colour word (12 bits): the console's byte"""
    out = bytearray()
    for w in range(4096):
        r, g, b = nearest((w & 15) / 15, (w >> 4 & 15) / 15, (w >> 8) / 15)
        out.append(r | g << 2 | b << 4)
    for r, g, b in [e[0] for e in ALL]:
        assert out[r * 5 | g * 80 | b * 1280] == r | g << 2 | b << 4
    return bytes(out)


def word(c):
    """0..3 a channel -> the Game Gear word the table gives it back for"""
    return c[0] * 5 | c[1] * 80 | c[2] * 1280
