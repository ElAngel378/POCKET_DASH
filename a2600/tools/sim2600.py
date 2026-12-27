"""A small 6507 + timer simulator: does a ROM write the sounds Furnace plays, in 262-line frames?"""
WR = {}


class Sim:
    def __init__(self, rom, joy=0xFF):
        n = len(rom) // 4096
        self.first = {16: 0x1FE0, 8: 0x1FF4}.get(n, 0x1FF6)              # the bank switches: EF, F4 or F6
        self.past = self.first + n
        self.rom, self.bank, self.ram = rom, 3 if n < 16 else 15, bytearray(128)
        self.a = self.x = self.y = 0
        self.s, self.n, self.z, self.c, self.v, self.d = 0xFF, 0, 0, 0, 0, 0
        self.cyc = 0
        self.t_at, self.t_val, self.t_len = 0, 0, 64
        self.joy, self.tia, self.frames, self.aud = joy, bytearray(64), [], []
        self.latch, self.switches, self.strays = None, 255, []
        self.worst = 0                                   # latest WSYNC cycle in a line
        self.pc = self.rd(0xFFFC) | self.rd(0xFFFD) << 8

    def rd(self, a):
        a &= 0x1FFF
        if a & 0x1000:
            if self.first <= a < self.past:
                self.bank = a - self.first
            return self.rom[self.bank * 4096 + (a & 4095)]
        if a & 0x280 == 0x80:
            return self.ram[a & 127]
        if a & 0x280 == 0x280:
            if a & 7 == 4:
                k, e = self.t_len, self.cyc - self.t_at      # (as Stella: N - 1 at once, 0 after N - 1 steps; then fast)
                return self.t_val - 1 - e // k if e < self.t_val * k else self.t_val * k - 1 - e & 255
            return self.joy if a & 7 == 0 else self.switches if a & 7 == 2 else 255
        return 0x80 if a & 15 == 12 else 0               # INPT4: not pressed

    def wr(self, a, v):
        a &= 0x1FFF
        if a & 0x1000:
            self.rd(a)
        elif a & 0x280 == 0x80:
            self.ram[a & 127] = v
        elif a & 0x280 == 0x280:
            if a in (0x296, 0x297):
                self.t_val, self.t_at, self.t_len = v, self.cyc, 64 if a == 0x296 else 1024
        else:
            r = a & 63
            if r == 2:
                self.cyc = -(-self.cyc // 76) * 76
            if r == 0 and v & 2 and not self.tia[0] & 2:
                self.frames.append(self.cyc // 76)
                self.aud.append(tuple(self.tia[0x15:0x1B]))
            self.tia[r] = v

    def stray(self, a, b):
        """over a page's end the 6507 first reads in the wrong page, and the cartridge hears it: at a bank switch or where its
        RAM is written that does harm (it did in the icon select, in Stella)"""
        if a >> 8 != b >> 8:
            a = (a & 0xFF00 | b & 255) & 0x1FFF
            if self.first <= a < self.past and a != self.first + self.bank or 0x1000 <= a < 0x1080:
                if (self.bank, self.pc, a) not in self.strays:
                    print(f"STRAY READ: bank {self.bank}, {self.pc:04X} reads {a:04X}")
                    self.strays.append((self.bank, self.pc, a))
                self.rd(a)

    def nz(self, v):
        v &= 255
        self.n, self.z = v >> 7, v == 0
        return v

    def step(self):
        f = lambda: self.next()
        op = self.next()
        hi, lo = op >> 5, op & 31
        ea = None
        rdw = lambda z: self.rd(z & 255) | self.rd(z + 1 & 255) << 8
        # flow and implied
        if op == 0x20:
            t = f() | f() << 8
            r = self.pc - 1
            self.push(r >> 8 & 255), self.push(r & 255)
            self.pc, k = t, 6
        elif op == 0x60:
            self.pc, k = (self.pull() | self.pull() << 8) + 1, 6
        elif op == 0x4C:
            self.pc, k = f() | f() << 8, 3
        elif op == 0x6C:
            t = f() | f() << 8
            self.pc, k = self.rd(t) | self.rd(t + 1) << 8, 5
        elif op == 0x08:
            self.push(bool(self.n) << 7 | bool(self.v) << 6 | 0x30 | bool(self.z) << 1 | bool(self.c))
            k = 3
        elif op == 0x28:
            v = self.pull()
            self.n, self.v, self.z, self.c, k = v >> 7, v >> 6 & 1, v >> 1 & 1, v & 1, 4
        elif op == 0xB3:                                 # lax (zp),y: the menu's words
            b = rdw(f())
            k = 5 + (b >> 8 != b + self.y >> 8)
            self.stray(b, b + self.y)
            self.a = self.x = self.nz(self.rd(b + self.y))
        elif lo == 0x10:
            o = f()
            flag = (self.n, self.v, self.c, self.z)[op >> 6]
            k = 2
            if bool(flag) == bool(op & 32):
                t = self.pc + (o ^ 128) - 128
                k += 1 + (t >> 8 != self.pc >> 8)
                self.stray(self.pc, t)
                self.pc = t
        elif op in IMPLIED:
            k = IMPLIED[op](self) or 2
        else:
            cc, mode = op & 3, op >> 2 & 7
            k = 2
            store = hi == 4
            if cc == 1:
                table = ("izx", "zp", "imm", "abs", "izy", "zpx", "aby", "abx")
            elif cc == 2:
                table = ("imm", "zp", "acc", "abs", "?", "zpx", "?", "abx")
            else:
                table = ("imm", "zp", "?", "abs", "?", "zpx", "?", "abx")
            m = table[mode]
            rmw = cc == 2 and hi not in (4, 5)
            ix = self.y if cc == 2 and hi in (4, 5) else self.x
            if m == "imm":
                ea, self.pc = self.pc, self.pc + 1
            elif m == "zp":
                ea, k = f(), 3
            elif m == "zpx":
                ea, k = f() + ix & 255, 4
            elif m == "abs":
                ea, k = f() | f() << 8, 4
            elif m in ("abx", "aby"):
                b = f() | f() << 8
                ea = b + (self.y if m == "aby" else ix)
                k = 5 if store else 4 + (b >> 8 != ea >> 8)
                self.stray(b, ea)
            elif m == "izx":
                ea, k = rdw(f() + self.x), 6
            elif m == "izy":
                b = rdw(f())
                ea = b + self.y
                k = 6 if store else 5 + (b >> 8 != ea >> 8)
                self.stray(b, ea)
            elif m == "?":
                raise RuntimeError(f"opcode {op:02x} at {self.pc - 1:04x}")
            if rmw:
                k += 0 if m == "acc" else 3 if m == "abx" else 2
            self.cyc += k
            k = 0
            if cc == 1:
                if hi == 4:
                    self.wr(ea, self.a)
                else:
                    v = self.rd(ea)
                    if hi == 0: self.a = self.nz(self.a | v)
                    elif hi == 1: self.a = self.nz(self.a & v)
                    elif hi == 2: self.a = self.nz(self.a ^ v)
                    elif hi == 5: self.a = self.nz(v)
                    elif hi == 6: self.cmp(self.a, v)
                    else:
                        if hi == 7:
                            v ^= 255
                        r = self.a + v + self.c
                        self.v = (self.a ^ r) & (v ^ r) & 128
                        self.c = r > 255
                        self.a = self.nz(r)
            elif cc == 2:
                if hi == 4: self.wr(ea, self.x)
                elif hi == 5: self.x = self.nz(self.rd(ea))
                else:
                    v = self.a if m == "acc" else self.rd(ea)
                    if hi == 6: v -= 1
                    elif hi == 7: v += 1
                    elif hi in (0, 1):
                        v = v << 1 | (self.c if hi else 0)
                        self.c = v >> 8
                    else:
                        c = v & 1
                        v = v >> 1 | (self.c * 128 if hi == 3 else 0)
                        self.c = c
                    v = self.nz(v)
                    if m == "acc": self.a = v
                    else: self.wr(ea, v)
            else:
                if hi == 4: self.wr(ea, self.y)
                elif hi == 5: self.y = self.nz(self.rd(ea))
                elif hi == 6: self.cmp(self.y, self.rd(ea))
                elif hi == 7: self.cmp(self.x, self.rd(ea))
                elif hi == 1:
                    v = self.rd(ea)
                    self.n, self.v, self.z = v >> 7, v >> 6 & 1, not v & self.a
                else: raise RuntimeError(f"opcode {op:02x}")
        self.cyc += k

    def cmp(self, a, v):
        self.c = a >= v
        self.nz(a - v)

    def next(self):
        v = self.rd(self.pc)
        self.pc += 1
        return v

    def push(self, v):
        self.wr(0x80 | self.s & 127, v)
        self.s = self.s - 1 & 255

    def pull(self):
        self.s = self.s + 1 & 255
        return self.rd(0x80 | self.s & 127)


def _set(**kw):
    def go(m):
        for k, g in kw.items():
            setattr(m, k, g(m))
    return go


def _push(m):
    m.push(m.a)
    return 3


def _pull(m):
    m.a = m.nz(m.pull())
    return 4


IMPLIED = {
    0xEA: _set(), 0x78: _set(), 0xD8: _set(d=lambda m: 0), 0x18: _set(c=lambda m: 0), 0x38: _set(c=lambda m: 1),
    0xAA: _set(x=lambda m: m.nz(m.a)), 0xA8: _set(y=lambda m: m.nz(m.a)), 0x8A: _set(a=lambda m: m.nz(m.x)),
    0x98: _set(a=lambda m: m.nz(m.y)), 0x9A: _set(s=lambda m: m.x), 0xBA: _set(x=lambda m: m.nz(m.s)),
    0xCA: _set(x=lambda m: m.nz(m.x - 1)), 0x88: _set(y=lambda m: m.nz(m.y - 1)),
    0xE8: _set(x=lambda m: m.nz(m.x + 1)), 0xC8: _set(y=lambda m: m.nz(m.y + 1)), 0x48: _push, 0x68: _pull,
}


def check(rom, song, want, name, lab):
    """play the song in the ROM once around and on: every frame's registers; some frames' length"""
    m = Sim(rom)
    waits, line, after = (lab["@vb"], lab["@os"]), lab["@line"], lab["@drawn"]

    def run(k, fast=False):
        k += len(m.frames)
        while len(m.frames) < k:
            if fast and m.pc in waits:                   # to the timer's end
                m.cyc = max(m.cyc, m.t_at + m.t_val * 64)
            elif fast and m.pc == line:
                m.cyc, m.pc, m.y = m.cyc + 192 * 76, after, 0
            m.step()
    run(3)
    for _ in range(song):                                # joystick to the right
        for m.joy in (0x7F, 0xFF):
            run(3)
    if m.ram[lab["song"] - 128] != song:
        print(f"{name}: the joystick did not choose it")
        return False
    run(4)
    first, n = len(m.frames), len(want[0])
    run(150)
    lines = {b - a for a, b in zip(m.frames[first:], m.frames[first + 1:])}
    run(n + 100, True)
    got = m.aud[first:]
    exp = [(a[0], b[0], a[1], b[1], a[2], b[2]) for a, b in zip(*want)]

    def same(g, e):                                      # (a silent channel's sound does not matter)
        return all(g[k] == e[k] and (not e[k] or (g[k - 4], g[k - 2]) == (e[k - 4], e[k - 2])) for k in (4, 5))
    at = max(range(20), key=lambda o: sum(same(g, exp[(i + o) % n]) for i, g in enumerate(got[:600])))
    bad = [i for i, g in enumerate(got) if not same(g, exp[(i + at) % n])]
    print(f"{name}: {len(got)} frames played, {len(bad)} differ from Furnace {bad[:5]}, lines per frame {sorted(lines)}")
    return not bad and lines == {262}
