"""Turns a PC Engine Furnace song into the byte streams pce/src/music.s plays.

One stream per channel (PSG 1, 2, 3, 5), cut into bundles: what happens on a tick, then a wait.
    0p ll        period              10 nn  noise register     11 nn  left / right volume
    12           channel off         13     end of the song
    14 aa aa rr rr  loop: go on at address a, wave phases at r
    15 nn aa aa  play n bundles from address a (never inside another one)
    16 nn        register 4 = n      17     the tick clock starts afresh
    20-3F        wait 1-32 ticks     80-FF  wait 33-160
    40-5F        volume              60-7F ll  load wave (13 bits)

Phases: a wave that is loaded while a note sounds must start where the old one was, or it clicks.
Furnace's own estimate assumes even ticks; here the chip's position is worked out from the real
length of every tick (the timer counts 1024 CPU cycles) and the time music.s takes to reach each
write (COST), and stored, one byte per load. A load that would change nothing is left out.
"""
from pce_trace import trace

CPU = 315e6 / 44
PSG = (0, 1, 2, 4)
LAST_WAIT = 160
# CPU cycles in music.s: counted by hand, check_player.py's phase numbers show whether they still fit
COST = dict(enter=90, idle=18, chan=14, period=58, volume=48, wave=430, other=75, wait=45)
WAVE_STOPS, WAVE_STARTS = 125, 420              # within a wave load: old wave off, new wave on


class Clock:
    """The timer values music.s sets, one per interrupt; `split` interrupts make a tick."""

    def __init__(self, hz):
        self.split = 1
        while CPU / 1024 / hz / self.split > 126:
            self.split += 1
        self.step = round(CPU / 1024 / hz / self.split * 256)
        self.acc, self.now = 0, 0
        self.next = self.step >> 8

    def tick(self):
        """length of the tick that starts now, in CPU cycles"""
        n = 0
        for _ in range(self.split):
            n += self.next
            self.acc += self.step & 255
            self.next = (self.step >> 8) + (self.acc >> 8)
            self.acc &= 255
        return n * 1024


def find_loop(ticks):
    """(first tick of the loop, its length, exact?) or None.

    An uneven tempo can make the second round a tick shorter or longer than the first, so that they
    never line up; then the first round itself is repeated.
    """
    marks = [n for n, t in enumerate(ticks) if t.loop]
    if len(marks) < 2:
        return None
    length = marks[1] - marks[0]
    last = -1
    for n in range(len(ticks) - 1 - length):
        if ticks[n].writes != ticks[n + length].writes:
            last = n
    start = last + 1
    intro = marks[0] + 1 - length
    return (start, length, True) if start <= intro + length // 2 else (0, marks[0] + 1, False)


def channel(ticks, count, loop, psg, hz, waves, busy):
    """[(tick, bytes)] for the ticks with something to do, the phases, and the phases before the loop.

    busy[n] is how far into tick n the player gets to this channel; moved on for the next one.
    """
    clk = Clock(hz)
    out, phases, at_loop = [], [], 0
    reg = {}
    wave, pos, restart, stats = None, 0.0, False, [0, 0]
    start = seen = now = 0                                # cycles: this tick, `pos` is from, this op

    def play():
        """moves `pos` on to now, with the registers as they were until now"""
        nonlocal pos, seen
        if (heard[4] or 0) & 128 and not heard[7] & 128:
            pos = (pos + (now - seen) / 2 / (heard[3] << 8 | heard[2] or 4096)) % 32
        seen = now
    heard = {2: 0, 3: 0, 4: 0, 7: 0}
    for n in range(count):
        ops = bytearray()
        now = start + busy[n]
        if loop and n == loop[0]:
            reg, wave, at_loop = {}, None, len(phases)
            if psg == PSG[0]:
                ops.append(0x17)
            clk.acc = 0
            if not loop[2]:
                ops.append(0x12)
        for c, a, v in ticks[n].writes:
            if c != psg or a in (1, 8, 9):
                continue
            if a == "reset":
                restart = True
            elif a == "wave":
                data, vol = v
                stats[0] += 1
                noise = reg.get(7, 0) & 128
                if data != wave or restart:
                    now += WAVE_STOPS
                    play()
                    if restart:
                        pos = 0.0
                    p = int(pos) & 31
                    i = waves.setdefault(data, len(waves))
                    if i > 0x1FFF:
                        raise ValueError("more than 8192 waves")
                    ops += bytes((0x60 | i >> 8, i & 255))
                    phases.append(0 if noise else p)
                    pos = float(p)                        # a channel that is switched on starts a whole step
                    seen = now + WAVE_STARTS - WAVE_STOPS
                    now += COST["wave"] - WAVE_STOPS
                    wave, stats[1] = data, stats[1] + 1
                    if 4 not in reg or not reg[4] & 128:
                        reg[4] = None
                restart = False
                if vol is not None and reg.get(4) != vol:
                    ops.append(0x40 | vol & 31)
                    now += COST["volume"]
                    play()
                    reg[4] = heard[4] = vol
            elif reg.get(a) == v:
                continue
            else:
                reg[a] = v
                if a == 2 or a == 3:
                    reg["f"] = True
                elif a == 4:
                    now += COST["volume"]
                    play()
                    heard[4] = v
                    ops += bytes((0x12,)) if v == 0 else bytes((0x40 | v & 31,)) if v & 0xE0 == 0x80 else bytes((0x16, v))
                elif a == 5:
                    ops += bytes((0x11, v))
                elif a == 7:
                    now += COST["other"]
                    play()
                    heard[7] = v
                    ops += bytes((0x10, v))
                else:
                    raise ValueError(f"register {a}")
        if reg.pop("f", False):                          # once a tick, last: Furnace does it last too
            ops += bytes((reg.get(3, 0) & 15, reg.get(2, 0)))
            now += COST["period"]
            play()
            heard[2], heard[3] = reg.get(2, 0), reg.get(3, 0) & 15
        busy[n] += COST["idle"]
        if ops:
            out.append((n, bytes(ops)))
            busy[n] = now - start + COST["idle"] + COST["chan"] + COST["wait"]
        start += clk.tick()
    return out, phases, at_loop, stats


def bundles(events, count, loop):
    """[bytes] with the waits, and the index of the loop's first bundle"""
    stops = {n for n, _ in events} | {0} | ({loop[0]} if loop else set())
    ops, order = dict(events), sorted(stops)
    out, first = [], 0
    for n, nxt in zip(order, order[1:] + [count]):
        if loop and n == loop[0]:
            first = len(out)
        gap, b = nxt - n, ops.get(n, b"")
        while gap > LAST_WAIT:
            out.append(b + bytes((0x80 + LAST_WAIT - 33,)))
            b, gap = b"", gap - LAST_WAIT
        out.append(b + bytes((0x1F + gap if gap <= 32 else 0x80 + gap - 33,)))
    return out, first


class Packer:
    """Writes bundles, and calls to earlier ones where that is shorter."""

    def __init__(self):
        self.data = bytearray()
        self.addr, self.seq, self.at = [], [], {}      # literal bundles; None ends a run

    def add(self, items, first):
        i, n, start = 0, len(items), None
        while i < n:
            if i == first:
                start = len(self.data)
                self.seq.append(None)
                self.addr.append(0)
            limit = min(n - i, 255, first - i if i < first else 255)
            best, where = 4, None
            for p in self.at.get(items[i], ())[-300:]:
                k = size = 0
                while k < limit and p + k < len(self.seq) and self.seq[p + k] == items[i + k]:
                    size += len(items[i + k])
                    k += 1
                if size > best:
                    best, where, length = size, self.addr[p], k
            if where is None:
                self.at.setdefault(items[i], []).append(len(self.seq))
                self.seq.append(items[i])
                self.addr.append(len(self.data))
                self.data += items[i]
                i += 1
            else:
                self.data += bytes((0x15, length, where & 255, where >> 8))
                self.seq.append(None)
                self.addr.append(0)
                i += length
        self.seq.append(None)
        self.addr.append(0)
        return start


def compile_song(fur):
    """{data, streams [(address, phases address)], step, split, waves {32 steps: number}, ...}.

    Addresses are from the start of the data; relocate() makes them final.
    """
    init, ticks = trace(fur)
    waves = {}
    loop = find_loop(ticks)
    count = loop[0] + loop[1] if loop else len(ticks) - 1
    hzs = {round(t.hz, 4) for t in ticks[:count]}
    hz = ticks[0].hz
    if len(hzs) > 1:
        raise ValueError(f"{fur.name}: the tempo changes ({sorted(hzs)[:4]})")
    pk, fix, chans, loads = Packer(), [], [], [0, 0]
    busy = [COST["enter"]] * count
    for psg in PSG:
        ev, phases, at_loop, st = channel(ticks, count, loop, psg, hz, waves, busy)
        loads = [a + b for a, b in zip(loads, st)]
        items, first = bundles(ev, count, loop)
        begin = len(pk.data)
        back = pk.add(items, first if loop else 0)
        if loop:
            fix.append((len(pk.data) + 3, len(chans), at_loop))
            pk.data += bytes((0x14, back & 255, back >> 8, 0, 0))
        else:
            pk.data.append(0x13)
        chans.append((begin, phases))
    streams, cuts = [], []
    code = len(pk.data)
    for begin, phases in chans:
        cuts.append(len(pk.data))
        streams.append((begin, len(pk.data)))
        pk.data += bytes(phases)
    for where, c, at in fix:
        pk.data[where:where + 2] = (cuts[c] + at).to_bytes(2, "little")
    clk = Clock(hz)
    return dict(data=bytes(pk.data), code=code, streams=streams, step=clk.step, split=clk.split,
                count=count, loop=loop, hz=hz, loads=loads, waves=waves)


def relocate(song, base, ids):
    """the data with every address moved by `base` and wave n called ids[n]"""
    d, p = bytearray(song["data"]), 0

    def move(q):
        d[q:q + 2] = (int.from_bytes(d[q:q + 2], "little") + base).to_bytes(2, "little")
    while p < song["code"]:
        c = d[p]
        if c == 0x15:
            move(p + 2)
            p += 4
        elif c == 0x14:
            move(p + 1)
            move(p + 3)
            p += 5
        elif 0x60 <= c < 0x80:
            i = ids[(c & 31) << 8 | d[p + 1]]
            d[p:p + 2] = bytes((0x60 | i >> 8, i & 255))
            p += 2
        else:
            p += 2 if c < 0x12 or c == 0x16 else 1
    return bytes(d)
