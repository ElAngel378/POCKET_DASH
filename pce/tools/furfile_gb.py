"""Read Game Boy Furnace songs (.fur, formats 228-239 = Furnace 0.6.8.x) and run their macros."""
import math
import struct
import zlib
from pathlib import Path

VOL, ARP, DUTY, WAVE, PITCH, PANL, PANR, PHASE = 0, 1, 2, 3, 4, 12, 13, 14
FIXED = 0x40000000


class Macro:
    def __init__(self, vals, loop=255, rel=255, mode=0, open_=0, delay=0, speed=1):
        self.vals, self.loop, self.rel, self.mode = list(vals), loop, rel, mode
        self.open, self.delay, self.speed = open_ & 0x3F, delay, speed

    type = property(lambda s: s.open >> 1 & 3)          # 0 sequence, 1 ADSR, 2 LFO

    def copy(self, vals):
        return Macro(vals, self.loop, self.rel, self.mode, self.open, self.delay, self.speed)

    def pack(self, code):
        lo, hi = min(self.vals), max(self.vals)
        w, f = ((0, "B") if lo >= 0 and hi < 256 else (1, "b") if lo >= -128 and hi < 128
                else (2, "h") if lo >= -32768 and hi < 32768 else (3, "i"))
        return struct.pack("<8B", code, len(self.vals), self.loop, self.rel, self.mode,
                           self.open | w << 6, self.delay, self.speed) + \
            struct.pack(f"<{len(self.vals)}{f}", *self.vals)


class Ins:
    def __init__(self):
        self.name, self.macros, self.ws, self.hw = "", {}, None, []
        self.env_vol, self.env_dir, self.env_len, self.sound_len = 15, 0, 2, 64
        self.soft = self.always = self.fade = False


class Row:
    __slots__ = ("note", "ins", "vol", "fx")

    def __init__(self):
        self.note = self.ins = self.vol = -1
        self.fx = []

    def key(self):
        return (self.note, self.ins, self.vol, tuple(self.fx))


def cstr(d, p):
    e = d.index(0, p)
    return d[p:e].decode("utf-8", "replace"), e + 1


def read_ins(d, p):
    n = struct.unpack_from("<I", d, p + 4)[0]
    ins, q, end = Ins(), p + 12, p + 8 + n
    while q < end and d[q:q + 2] != b"EN":
        code, ln = d[q:q + 2], struct.unpack_from("<H", d, q + 2)[0]
        b = d[q + 4:q + 4 + ln]
        q += 4 + ln
        if code == b"NA":
            ins.name = cstr(b, 0)[0]
        elif code == b"GB":
            ins.env_len, ins.env_dir, ins.env_vol, ins.sound_len = b[0] >> 5, b[0] >> 4 & 1, b[0] & 15, b[1]
            ins.soft, ins.always = bool(b[2] & 1), bool(b[2] & 2)
            ins.hw = [struct.unpack_from("<BH", b, 4 + 3 * k) for k in range(b[3])]
        elif code == b"MA":
            r = 2
            while r < len(b) and b[r] != 255:
                c, n2, loop, rel, mode, op, delay, speed = b[r:r + 8]
                size, f = [(1, "B"), (1, "b"), (2, "h"), (4, "i")][op >> 6]
                if n2:
                    ins.macros[c] = Macro(struct.unpack_from(f"<{n2}{f}", b, r + 8), loop, rel, mode,
                                          op, delay, speed)
                r += 8 + n2 * size
        elif code == b"WS":
            ins.ws = bytes(b)
    return ins


def read_pattern(d, p, plen):
    n = struct.unpack_from("<I", d, p + 4)[0]
    ch, idx = d[p + 9], struct.unpack_from("<H", d, p + 10)[0]
    _, q = cstr(d, p + 12)
    rows, r, end = [Row() for _ in range(plen)], 0, p + 8 + n
    while q < end and r < plen:
        m = d[q]
        q += 1
        if m == 255:
            break
        if m & 128:
            r += (m & 127) + 2
            continue
        if m:
            em = 0
            if m & 32:
                em |= d[q]
                q += 1
            if m & 64:
                em |= d[q] << 8
                q += 1
            em |= m >> 3 & 3
            row = rows[r]
            for bit, name in ((1, "note"), (2, "ins"), (4, "vol")):
                if m & bit:
                    setattr(row, name, d[q])
                    q += 1
            for k in range(8):
                c = v = -1
                if em >> 2 * k & 1:
                    c = d[q]
                    q += 1
                if em >> 2 * k & 2:
                    v = d[q]
                    q += 1
                if c >= 0:
                    row.fx.append((c, max(v, 0)))
        r += 1
    return ch, idx, rows


class Song:
    def __init__(self, path):
        d = Path(path).read_bytes()
        if d[:16] != b"-Furnace module-":
            d = zlib.decompress(d)
        self.d, self.ver = d, struct.unpack_from("<H", d, 16)[0]
        ip = struct.unpack_from("<I", d, 20)[0]
        if d[ip:ip + 4] != b"INFO" or not 228 <= self.ver < 240:
            raise ValueError(f"format version {self.ver}: only 228-239 are supported")
        p = ip + 8
        self.head = d[p:p + 24]
        self.chips = d[p + 24:p + 120]                   # ids, volumes, pannings
        self.timebase, self.s1, self.s2 = d[p], d[p + 1], d[p + 2]
        self.hz, self.plen, self.olen = struct.unpack_from("<fHH", d, p + 4)
        ni, nw, ns, np = struct.unpack_from("<HHHI", d, p + 14)
        if self.chips[0] != 4 or self.chips[1]:
            raise ValueError("not a single-chip Game Boy song")
        a = q = p + 24 + 96 + 128
        self.name, q = cstr(d, q)
        _, q = cstr(d, q)
        q += 4
        self.linear = d[q + 1]
        q += 20
        self.mid = d[a:q]                                # name, author, tuning, 20 flags
        ptr = struct.unpack_from(f"<{ni + nw + ns + np}I", d, q)
        q += 4 * len(ptr)
        self.orders = [list(d[q + c * self.olen:q + (c + 1) * self.olen]) for c in range(4)]
        q += 4 * self.olen + 4 + 8                       # + effect columns, shown, collapsed
        for _ in range(8):
            _, q = cstr(d, q)
        self.comment, q = cstr(d, q)
        end = ip + 8 + struct.unpack_from("<I", d, ip + 4)[0]
        x = q + 4 + 28 + 4                               # master volume, flags, virtual tempo
        for _ in range(2):
            _, x = cstr(d, x)
        self.subsongs = d[x]                             # further subsongs are left out
        self.tail = d[q:x] + bytes(4) + d[x + 4 + 4 * self.subsongs:end]
        self.tempo = struct.unpack_from("<HH", d, q + 32)        # virtual tempo: rows run at a / b
        self.ins = [read_ins(d, x) for x in ptr[:ni]]
        self.waves = []
        for x in ptr[ni:ni + nw]:
            _, w = cstr(d, x + 8)
            ln, _, hi = struct.unpack_from("<3I", d, w)
            self.waves.append((struct.unpack_from(f"<{ln}i", d, w + 12), hi))
        self.pats = {}
        for x in ptr[ni + nw + ns:]:
            if d[x + 8]:
                continue
            ch, idx, rows = read_pattern(d, x, self.plen)
            self.pats[ch, idx] = rows
        blank = [Row() for _ in range(self.plen)]
        self.rows = [[self.pats.get((c, o), blank) for o in self.orders[c]] for c in range(4)]


def fixed(v):
    """(is fixed, note) of an arp macro value"""
    if v < 0:
        return (False, v) if v & FIXED else (True, v | FIXED)
    return (True, v & ~FIXED) if v & FIXED else (False, v)


def fix(n):
    return n | FIXED if n >= 0 else n & ~FIXED


class MacroSim:
    """DivMacroStruct::doMacro"""

    def __init__(self, m, linger=False):
        self.m, self.linger = m, linger                  # linger: a volume macro holds its end
        self.pos = self.last = self.delay = self.val = 0
        self.began, self.has = True, True
        self.lfo = m.vals[13] if m.type == 2 else 0

    def tick(self, released=False):
        """the new value, or None"""
        m = self.m
        v = m.vals
        if released and m.type == 1 and self.last < 3:
            self.delay = 0
        if released and m.type == 0 and self.pos < m.rel < len(v) and m.open & 8:
            self.delay, self.pos = 0, m.rel
        if self.delay > 0:
            self.delay -= 1
            return self.val if self.linger else None
        self.delay = m.delay if self.began and m.delay else m.speed - 1
        self.began = False
        if not self.has:
            return None
        if m.type == 0:
            self.val = v[self.pos]
            self.pos += 1
            if self.pos > m.rel and not released:
                self.pos = m.loop if m.loop < len(v) and m.loop < m.rel else self.pos - 1
            if self.pos >= len(v):
                if m.loop < len(v) and (m.loop >= m.rel or m.rel >= len(v)):
                    self.pos = m.loop
                elif self.linger:
                    self.pos -= 1
                else:
                    self.has = False
            return self.val
        if m.type == 1:
            if released and self.last < 3:
                self.last = 3
            if self.last == 0:
                self.pos += v[2]
                if self.pos > 255:
                    self.pos, self.last, self.delay = 255, 1, v[3]
            elif self.last == 1:
                self.pos -= v[4]
                if self.pos <= v[5]:
                    self.pos, self.last, self.delay = v[5], 2, v[6]
            elif self.last < 4:
                self.pos -= v[7] if self.last == 2 else v[8]
                if self.pos < 0:
                    self.pos, self.last = 0, 4
            else:
                self.pos = 0
                self.has = self.linger
            x = self.pos
        else:
            self.lfo = self.lfo + v[11] & 1023
            x = [(1023 - self.lfo if self.lfo & 512 else self.lfo) >> 1, self.lfo >> 2,
                 255 if self.lfo & 512 else 0][min(v[12] & 3, 2)]
        lo, hi = v[0], v[1]
        self.val = (lo + ((x + (hi - lo) * x) >> 8) if hi > lo
                    else hi + (((255 - x) + (lo - hi) * (255 - x)) >> 8))
        return self.val


def seq_macro(vals):
    """a one-shot macro from per-tick values: its constant tail is cut, a long one runs slower"""
    vals = list(vals)
    while len(vals) > 1 and vals[-1] == vals[-2]:
        vals.pop()
    k = -(-len(vals) // 255)
    return Macro(vals[::k], speed=k)


def flat_macro(m):
    """an ADSR or LFO macro as a sequence"""
    if m.type == 2:
        n = 1024 // math.gcd(1024, m.vals[11] or 1024) * m.speed
        s = MacroSim(m, True)
        vals = [s.tick() or 0 for _ in range(n)]
        k = -(-len(vals) // 255)
        return Macro(vals[::k], loop=0, speed=k)
    s, held = MacroSim(m, True), []
    while len(held) < 2000 and s.last < 4:
        if s.last == 2 and not m.vals[7] or s.last == 1 and not m.vals[4] or s.last == 0 and not m.vals[2]:
            break                                        # it stays here until the release
        held.append(s.tick() or 0)
    s.delay = 0
    held.append(s.tick() or 0)
    while len(held) > 1 and held[-1] == held[-2]:
        held.pop()
    r, tail = MacroSim(m, True), []
    r.pos, r.last, r.began = s.pos, max(s.last, 3), False
    while len(tail) < 2000 and r.last < 4 and m.vals[8]:
        tail.append(r.tick(True) or 0)
    k = -(-(len(held) + len(tail) + 1) // 254)
    held, tail = held[::k], tail[::k] + ([min(m.vals[:2])] if m.vals[8] else [])
    return Macro(held + tail, rel=len(held) - 1 if tail else 255, open_=8 if tail else 0, speed=k)
