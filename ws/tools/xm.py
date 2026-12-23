#!/usr/bin/env python3
"""XM modules for the WonderSwan mixer (ws/src/mix.S): plays a module tick by tick as a tracker does, and writes down per tick what each
of its 8 channels does (sample started, speed, volume). Samples are resampled so that none is read faster than one value a
sample out: no whistling from too high notes, and none is unrolled at run time.

song(path) -> Song; Song.render(mode) the exact sound of the mixer, in numpy (check_xm.py compares it with libopenmpt's)."""
import struct
from pathlib import Path

import numpy as np

RATE = 12000
RUN = 208                       # values readable past a sample's end


def load(p):
    d = Path(p).read_bytes()
    hs = struct.unpack_from("<I", d, 60)[0]
    ln, rst, nc, np_, ni, fl, speed, bpm = struct.unpack_from("<8H", d, 64)
    order, o, pats = d[80:80 + ln], 60 + hs, []
    for _ in range(np_):
        h, _, rows, sz = struct.unpack_from("<IBHH", d, o)
        q = o + h
        o = q + sz
        pat = []
        for _ in range(rows):
            row = []
            for _ in range(nc):
                n = [0] * 5
                if sz:
                    b = d[q]
                    q += 1
                    if b & 128:
                        for i in range(5):
                            if b >> i & 1:
                                n[i] = d[q]
                                q += 1
                    else:
                        n = [b, *d[q:q + 4]]
                        q += 4
                row.append(n)
            pat.append(row)
        pats.append(pat)
    ins = [None]
    for _ in range(ni):
        sz = struct.unpack_from("<I", d, o)[0]
        ns = struct.unpack_from("<H", d, o + 27)[0]
        b, i = d[o:o + sz], None
        if ns:
            shs = struct.unpack_from("<I", d, o + 29)[0]
            v = struct.unpack_from("<24H", b, 129)
            i = dict(map=b[33:129], env=[(v[2 * k], v[2 * k + 1]) for k in range(b[225])], sus=b[227], ls=b[228], le=b[229], vt=b[233],
                     vib=tuple(b[235:239]), fade=struct.unpack_from("<H", b, 239)[0], s=[])
        o += sz
        heads = []
        for _ in range(ns):
            heads.append(struct.unpack_from("<IIIBbBBb", d, o))
            o += shs
        for l, ls, ll, vol, ft, t, pan, rel in heads:
            w = 2 if t & 16 else 1
            x = np.cumsum(np.frombuffer(d[o:o + l], "<i2" if w == 2 else "i1").astype(np.int64))
            x = ((x + 32768) % 65536 - 32768) / 256 if w == 2 else ((x + 128) % 256 - 128).astype(float)
            o += l
            i["s"].append(dict(x=x, ls=ls // w, ll=ll // w if t & 3 else 0, pp=t & 3 == 2, vol=vol, fine=ft, rel=rel))
        ins.append(i)
    order = [k for k in order if k < len(pats)]
    return dict(order=order, rst=rst if rst < len(order) else 0, nc=nc, linear=fl & 1, speed=speed, bpm=bpm, pats=pats, ins=ins)


class Ch:
    def __init__(self):
        self.i = self.s = None
        self.period = self.target = self.vol = self.epos = self.fade = self.vpos = self.arp = self.vib = 0
        self.key = self.on = False
        self.mem = {}
        self.start = None


def env_value(e, x):
    for (a, v), (b, w) in zip(e, e[1:]):
        if x < b:
            return v + (w - v) * max(0, x - a) / max(1, b - a)
    return e[-1][1]


def play(m):
    """[(ticks per second, [per channel: (start, frequency, volume 0..64)])], the loop's tick. start: (instrument, sample, offset)"""
    ch, out, seen = [Ch() for _ in range(m["nc"])], [], {}
    speed, bpm, o, r, gvol, unknown = m["speed"], m["bpm"], 0, 0, 64, set()

    def period(s, n):
        n = n - 1 + s["rel"]
        return 7680 - n * 64 - s["fine"] / 2 if m["linear"] else 8363 * 1712 / (8363 * 2 ** ((n - 48 + s["fine"] / 128) / 12)) * 4

    def hz(p):
        return 8363 * 2 ** ((4608 - p) / 768) if m["linear"] else 8363 * 1712 * 4 / max(1, p)

    def note(c, n, i, v, e, x, off=0):
        if i and i < len(m["ins"]):
            c.i = m["ins"][i]
        if n == 97:
            c.key = False
            if c.i and not c.i["vt"] & 1:
                c.vol = 0
        elif n and c.i:
            s = c.i["s"][min(c.i["map"][n - 1], len(c.i["s"]) - 1)]
            p = period(s, n)
            if (e in (3, 5) or v >> 4 == 15) and c.on:
                c.target = p
            else:
                c.s, c.period, c.target, c.on, c.vpos = s, p, p, True, 0
                c.start = (c.s, off)
                if not i:
                    c.key, c.epos, c.fade = True, 0, 65536
        if i and c.i and n != 97:
            if c.s:
                c.vol = c.s["vol"]
            c.key, c.epos, c.fade = True, 0, 65536

    def mem(c, k, x):
        if x:
            c.mem[k] = x
        return c.mem.get(k, 0)
    while True:
        if (o, r) in seen:
            return out, seen[o, r], unknown
        seen[o, r] = len(out)
        row, jump = m["pats"][m["order"][o]][r], None
        for n, i, v, e, x in row:
            if e == 15 and x:
                if x < 32:
                    speed = x
                else:
                    bpm = x
        for t in range(speed):
            for c, (n, i, v, e, x) in zip(ch, row):
                c.arp = c.vib = 0
                delay = x & 15 if e == 14 and x >> 4 == 13 else 0
                if t == delay and (t == 0 or n or i):
                    note(c, n, i, v, e, x, mem(c, 9, x) * 256 if e == 9 else 0)
                    if 0x10 <= v <= 0x50:
                        c.vol = v - 16
                vh, vl = v >> 4, v & 15
                if t == 0:
                    if vh == 8:
                        c.vol -= vl
                    if vh == 9:
                        c.vol += vl
                    if vh == 15:
                        mem(c, 3, vl * 16)
                    if vh == 11:
                        mem(c, "vd", vl)
                    if e == 12:
                        c.vol = x
                    if e == 16:
                        gvol = min(64, x)
                    if e == 3:
                        mem(c, 3, x)
                    if e == 4:
                        mem(c, "vs", x >> 4)
                        mem(c, "vd", x & 15)
                    if e in (13, 11):
                        jump = (o + 1, (x >> 4) * 10 + (x & 15)) if e == 13 else (x, 0)
                    if e == 14:
                        if x >> 4 == 1:
                            c.period -= mem(c, "e1", x & 15) * 4
                        elif x >> 4 == 2:
                            c.period += mem(c, "e2", x & 15) * 4
                        elif x >> 4 == 10:
                            c.vol += mem(c, "ea", x & 15)
                        elif x >> 4 == 11:
                            c.vol -= mem(c, "eb", x & 15)
                        elif x >> 4 not in (8, 12, 13) and x:
                            unknown.add("E%X" % (x >> 4))
                    elif e not in (0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13, 15, 16):
                        unknown.add("%X" % e)
                else:
                    if vh == 6:
                        c.vol -= vl
                    if vh == 7:
                        c.vol += vl
                    if e == 1:
                        c.period -= mem(c, 1, x) * 4
                    if e == 2:
                        c.period += mem(c, 2, x) * 4
                    if e in (3, 5) or vh == 15:
                        d = c.mem.get(3, 0) * 4
                        c.period = max(c.target, c.period - d) if c.period > c.target else min(c.target, c.period + d)
                    if e in (5, 6, 10):
                        a = mem(c, 10, x)
                        c.vol += a >> 4 if a >> 4 else -(a & 15)
                    if e in (4, 6) or vh == 11:
                        c.vpos += c.mem.get("vs", 0)
                if e in (4, 6) or vh == 11:
                    c.vib = np.sin(c.vpos * np.pi / 32) * c.mem.get("vd", 0) * 8
                if e == 0 and x:
                    c.arp = (0, x >> 4, x & 15)[t % 3]
                if e == 14 and x >> 4 == 12 and t == x & 15:
                    c.vol = 0
                c.vol = max(0, min(64, c.vol))
            tick = []
            for c in ch:
                v = c.vol * gvol / 64
                if c.i and c.i["vt"] & 1 and c.i["env"]:
                    v *= min(64, env_value(c.i["env"], c.epos)) / 64
                    e = c.i["env"]
                    if not (c.key and c.i["vt"] & 2 and c.epos == e[min(c.i["sus"], len(e) - 1)][0]):
                        c.epos += 1
                        if c.i["vt"] & 4 and c.epos > e[c.i["le"]][0]:
                            c.epos = e[c.i["ls"]][0]
                if c.i and not c.key:
                    v *= c.fade / 65536
                    c.fade = max(0, c.fade - c.i["fade"] * 2)
                p = c.period + c.vib - (c.arp * 64 if m["linear"] else 0)
                f = hz(p) * (1 if m["linear"] else 2 ** (c.arp / 12)) if c.on else 0
                tick.append((c.start, f, v))
                c.start = None
            out.append((bpm / 2.5, tick))
        o, r = jump or (o, r + 1)
        if o < len(m["order"]) and r >= len(m["pats"][m["order"][o]]):
            o, r = o + 1, 0
        if o >= len(m["order"]):
            o, r = m["rst"], 0


def resample(x, n, ratio):
    """n values of x (0 beyond its ends) read every 1 / ratio, everything above half the new rate left out"""
    cut = min(1.0, ratio) * .94
    w = 24 / cut
    at = np.arange(n) / ratio
    k = np.arange(-int(w), int(w) + 2)
    i = np.floor(at).astype(int)[:, None] + k
    d = at[:, None] - i
    h = np.sinc(d * cut) * cut * np.where(abs(d) < w, .5 + .5 * np.cos(np.pi * d / w), 0)
    v = np.where((i >= 0) & (i < len(x)), x[np.clip(i, 0, len(x) - 1)], 0)
    return (v * h).sum(1)


class Song:
    def __init__(self, path, best=2.0, tempo=1.0):
        m = load(path)
        self.nc = m["nc"]
        ticks, loop, self.unknown = play(m)
        top, use = {}, {}
        now = [None] * self.nc
        for _, t in ticks:
            for c, (st, f, v) in enumerate(t):
                if st:
                    now[c] = st[0]
                if now[c] is not None and v > 0:
                    use[id(now[c])] = now[c]
                    top[id(now[c])] = max(top.get(id(now[c]), 0), f)
        self.smp, self.ratio, no = [], {}, {}      # bytes with what follows the end, end, loop length
        for k, s in use.items():
            x, ls, ll = s["x"], s["ls"], s["ll"]
            if ll:
                loop_ = x[ls:ls + ll]
                if s["pp"]:
                    loop_ = np.concatenate([loop_, loop_[::-1]])
                ll = len(loop_)
            want = min(best, RATE / top[k], 60000 / (ls + ll if ll else len(x)))     # (a bank: 64 KB)
            if ll:
                n = max(1, -(-256 // int(max(1, ll * want))))         # turns of the loop: its length comes out nearly whole
                new = max(1, int(ll * n * want))
                r = new / (ll * n)
                size = int(np.ceil(ls * r)) + new
                full = np.concatenate([x[:ls], np.tile(loop_, int(np.ceil((size + RUN + 80) / r / ll)) + 1)])
                y = resample(full, size + RUN, r)
            else:
                r, new = want, 0
                size = int(np.ceil(len(x) * r))
                y = np.concatenate([resample(x, size, r), np.zeros(RUN)])
            no[k], self.ratio[k] = len(self.smp), r
            self.smp.append((np.clip(np.round(y), -128, 127).astype(np.int8), size, new))
        # ticks as the mixer gets them: samples long, [(start or None: (no, offset), step 16.16, volume 0..64)]
        self.ticks, self.loop, err, now = [], loop, 0, [None] * self.nc
        for hz, t in ticks:
            err += RATE / hz / tempo
            n, row = int(round(err)), []
            err -= n
            for c, (st, f, v) in enumerate(t):
                if st:
                    now[c] = st[0]
                k = id(now[c])
                if now[c] is None or k not in no:
                    row.append((None, 0, 0))
                    continue
                a = None
                if st:
                    size, ll = self.smp[no[k]][1:]
                    a = int(st[1] * self.ratio[k])
                    a = (no[k], a if a < size else size - 1)
                row.append((a, min(65536, int(round(f * self.ratio[k] / RATE * 65536))), v))
            self.ticks.append((n, row))

    def voices(self, secs=None):
        """each channel alone at full scale: float, sample value * volume / 64"""
        n = sum(t[0] for t in self.ticks)
        if secs:
            n = min(n, int(secs * RATE))
        out, at = np.zeros((self.nc, n)), 0
        st = [[None, 0] for _ in range(self.nc)]
        for ln, row in self.ticks:
            if at >= n:
                break
            for c, (a, step, v) in enumerate(row):
                if a:
                    st[c] = [a[0], a[1] << 16]
                if st[c][0] is None:
                    continue
                y, size, ll = self.smp[st[c][0]]
                pos = st[c][1] + step * np.arange(ln + 1)
                i = pos[:-1] >> 16
                i = np.where(i < size, i, (size - ll + (i - size) % ll) if ll else size)     # (past a one-shot's end: zeros)
                k = min(ln, n - at)
                out[c, at:at + k] = y[i[:k]] * (v / 64)
                p = int(pos[-1])
                if p >> 16 >= size:
                    if ll:
                        p = (size - ll << 16) + (p - (size << 16)) % (ll << 16)
                    else:
                        st[c][0] = None
                st[c][1] = p
            at += ln
        return out
