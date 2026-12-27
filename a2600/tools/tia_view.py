"""The simulator with the cartridge's RAM and a picture: playfield, players and missile 1 as this game uses them.
Stella is the judge; this one can be scripted and looks at every line's timing."""
import colorsys

from PIL import Image

from sim2600 import Sim


def colour(v):
    """about the NTSC palette"""
    hue, lum = v >> 4, (v >> 1 & 7) / 7
    if not hue:
        return (int(lum * 236),) * 3
    h = ((hue - 1) * -25.7 + 52) % 360 / 360
    r, g, b = colorsys.hls_to_rgb(h, .16 + .62 * lum, .75)
    return int(r * 255), int(g * 255), int(b * 255)


class View(Sim):
    def __init__(self, rom, joy=0xFF):
        self.sc, self.log, self.fire = bytearray(128), [], False
        self.x = [0, 0, 0, 0]
        super().__init__(rom, joy)
        self.pos = {"p0": 0, "p1": 0, "m1": 0}

    def rd(self, a):
        a &= 0x1FFF
        if 0x1080 <= a < 0x1100:
            return self.sc[a - 0x1080]
        if a < 0x1000 and not a & 0x80 and a & 15 == 12:
            return 0 if self.fire else 0x80
        return super().rd(a)

    def wr(self, a, v):
        a &= 0x1FFF
        if 0x1000 <= a < 0x1080:
            self.sc[a - 0x1000] = v
            return
        if a < 0x1000 and not a & 0x80:
            super().wr(a, v)
            if a & 63 != 2:
                self.log.append((self.cyc, a & 63, v))
            return
        super().wr(a, v)

    def frame(self):
        """run one frame; its writes"""
        k = len(self.frames) + 1
        while len(self.frames) < k:
            self.step()
        log, self.log = self.log[:-1], self.log[-1:]
        return log


def start(m, level, icon=0, state=None):
    """through the menu into a level; state: as for `picture`"""
    state = {} if state is None else state
    ways = [(0xFF, 0), (0xFF, 1), (0xFF, 0)]
    if icon:                                                # the icon select: down, to the right, back
        ways += [(0xDF, 0), (0xFF, 0)] + [(0x7F, 0), (0xFF, 0)] * icon + [(0xEF, 0), (0xFF, 0)]
    ways += [(0x7F, 0), (0xFF, 0)] * ((level - 1) % 4)      # Stereo Madness first, Back on Track, Polargeist, Dry Out
    for m.joy, m.fire in ways:
        for _ in range(6):
            follow(m.frame(), state)
    m.fire = True
    while m.t_len != 1024:                               # the level's first instructions
        m.step()
    m.fire = False
    follow(m.frame(), state)


def follow(log, state):
    """a frame that is not looked at: only what it leaves behind"""
    r = state.setdefault("r", bytearray(64))
    pos = state.setdefault("pos", {16: 0, 17: 0, 19: 0})
    for cyc, a, v in log:
        if a in (16, 17, 19):
            pos[a] = (max(cyc % 76 * 3 - 68, -3) + (5 if a != 19 else 4) + (a == 16)) % 160
        elif a == 42:
            for p, h in ((16, 32), (17, 33), (19, 35)):
                pos[p] = (pos[p] - (r[h] >> 4 ^ 8) + (0 if cyc % 76 in (73, 74) else 8)) % 160
        else:
            r[a] = v
            if a in (27, 28):
                state.setdefault("old", [0, 0])[28 - a] = r[55 - a]


def picture(m, log, state):
    """state: the registers and positions from the frame before (a dict, kept up to date)"""
    if not log:
        return None
    r = state.setdefault("r", bytearray(64))
    pos = state.setdefault("pos", {16: 0, 17: 0, 19: 0})
    old = state.setdefault("old", [0, 0])
    first = m.frames[-2]
    img = Image.new("RGB", (160, 262))
    px = img.load()
    i = 0
    for line in range(262):
        hm = False
        for clk in range(-68, 160):
            t = (first + line) * 76 + (clk + 68) / 3
            while i < len(log) and log[i][0] <= t:
                _, a, v = log[i]
                i += 1
                if a in (16, 17, 19):
                    pos[a] = (max(clk, -3) + (5 if a != 19 else 4) + (a == 16)) % 160
                elif a == 42:
                    c = log[i - 1][0] % 76
                    for p, h in ((16, 32), (17, 33), (19, 35)):
                        n = r[h] >> 4 ^ 8
                        pos[p] = (pos[p] - n + (0 if c in (73, 74) else 8)) % 160
                else:
                    r[a] = v
                    if a == 27:                          # (as on the console: writing one shows the other's delayed one)
                        old[1] = r[28]
                    elif a == 28:
                        old[0] = r[27]
            if clk < 0 or r[1] & 2:
                continue
            c = r[9]
            d = clk // 4
            d = 39 - d if d > 19 and r[10] & 1 else d % 20
            bit = r[13] >> 4 + d & 1 if d < 4 else r[14] >> 11 - d & 1 if d < 12 else r[15] >> d - 12 & 1
            if bit:
                c = r[8]
            grp = [old[i] if r[37 + i] & 1 else r[27 + i] for i in (0, 1)]
            copies = {0: (0,), 1: (0, 16), 2: (0, 32), 3: (0, 16, 32), 4: (0, 64), 6: (0, 32, 64)}.get(r[5] & 7, (0,))
            for o in copies:
                k = (clk - pos[17] - o) % 160
                if r[5] & 7 == 5:
                    k = (k - 1) % 160 // 2
                if r[5] & 7 == 7:
                    k = (k - 1) % 160 // 4
                if k < 8 and grp[1] >> 7 - k & 1:
                    c = r[7]
                if r[30] & 2 and (clk - pos[19] - o) % 160 < 1 << (r[5] >> 4 & 3):
                    c = r[7]
            if r[4] & 7 in (5, 7):                       # (pos: of the double one, a dot further)
                k = (clk - pos[16]) % 160 // (2 if r[4] & 7 == 5 else 4)
                if k < 8 and grp[0] >> (k if r[11] & 8 else 7 - k) & 1:
                    c = r[6]
            else:
                for o in (0, 16, 32) if r[4] & 7 == 3 else (0,):
                    k = (clk - pos[16] + 1 - o) % 160
                    if k < 8 and grp[0] >> 7 - k & 1:
                        c = r[6]
            px[clk, line] = colour(c)
    return img
