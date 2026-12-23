#!/usr/bin/env python3
"""The game's music: Geometry Dash Advance's modules (ws/music/*.xm, 8 channels) for the mixer (ws/src/music.c).

What xm.py makes of a module, with its tempo set to the level's (TEMPO, from tempo.py) and as loud as it goes: where the sum would not fit,
all channels are taken back a little for that moment, worked out here, so it costs nothing while playing.
song(name of the Game Boy's song) -> dict(samples, notes, loop, secs), kept in ws/gen until something changes.

Notes, per tick: its length in samples, the number of channels with something new, for each: channel + 8 h: a sample starts (number, place) + 16:
its speed (fraction, whole) + 32: volume. Length 0: back to the loop, 1: on in the next bank."""
import hashlib
import pickle
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import xm

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "ws" / "gen"
MODULES = dict(stereomadness="STEREOMA", backontrack="BACKOT", polargeist="POLAR", dryout="DRY", baseafterbase="BASEAB", cantletgo="CANTLG",
               jumper="JUMPER", timemachine="TIME", cycles="CYCLES", xstep="XSTEP", clutterfunk="CLTRFNK", toe="TOE", electromanadventures="ELECTRO",
               clubstep="CLUBSTEP", electrodynamix="DYNAMIX", hexagonforce="HEXAGON", ultimate="ULTIMATE", menuloop="MENU_GDA", stayinsideme="PRACTICE")
# how much faster than written, ms later than the Game Boy's song at the start
TEMPO = dict(BACKOT=(1.0071, 0), POLAR=(1.0063, -10), DRY=(1.0069, 0), BASEAB=(1.0019, 0), CANTLG=(1.0116, 10),
             JUMPER=(1.0099, -10), TIME=(1.0036, -170), CYCLES=(1.0093, 0), XSTEP=(1.0076, 0), CLTRFNK=(1.0089, 10), TOE=(1.0077, 40),
             ELECTRO=(1.0098, 0), ULTIMATE=(1.0030, -10))
CUT = dict(STEREOMA=(1632, 1638))                   # ticks left out: a bar there has 17 rows, the original 16
DELAY = 152                                         # samples from the mixer to the ear (music.c: AHEAD - 200)
LOUD = 32                                           # effective loudness wanted (of 127)
TOP = 15500                                         # the sums' most: twice that is full scale, so one channel alone can reach it


def limiter(peak):
    """per tick, how far it has to be taken back: down over 8 ticks before, up again slowly"""
    g = np.minimum(1, TOP / np.maximum(peak, 1))
    for i in range(1, len(g)):
        g[i] = min(g[i], g[i - 1] + .02)
    for i in range(len(g) - 2, -1, -1):
        g[i] = min(g[i], g[i + 1] + .12)
    return g


def convert(name):
    tempo, late = TEMPO.get(name, (1.0, 0))
    s = xm.Song(ROOT / "ws" / "music" / (name + ".xm"), tempo=tempo)
    if name in CUT:
        a, b = CUT[name]
        assert not s.loop
        del s.ticks[a:b]
    amp = [127 / max(1, abs(y.astype(int)).max()) for y, _, _ in s.smp]     # every sample at its full 8 bits
    s.smp = [(np.round(y * k).astype(np.int8), e, l) for (y, e, l), k in zip(s.smp, amp)]
    now = [None] * 8
    for i, (n, row) in enumerate(s.ticks):
        for c, (a, step, v) in enumerate(row):
            if a:
                now[c] = a[0]
            row[c] = (a, step, v / amp[now[c]] if now[c] is not None else 0)
    v = s.voices()
    mix = v.sum(0)
    ends = np.cumsum([t[0] for t in s.ticks])
    peak = np.array([abs(q).max() for q in np.split(mix, ends[:-1])])
    lens = [t[0] for t in s.ticks]
    k0 = TOP / peak.max()
    for db in np.arange(0, 5.1, .5):                # louder until it is loud enough
        k = k0 * 10 ** (db / 20)
        g = limiter(peak * k)
        rms = np.sqrt(((mix * np.repeat(g, lens)) ** 2).mean()) * k / 128
        if rms >= LOUD:
            break
    over = 0
    for i, (n, row) in enumerate(s.ticks):
        for c, (a, step, vol) in enumerate(row):
            q = int(round(vol / 64 * k * g[i]))
            over += q > 127
            row[c] = (a, step, min(127, q))
    skip = DELAY + int(late * xm.RATE / 1000)       # into the song at the start; less than nothing: a wait
    waits = []
    while skip < 0:
        waits.append(min(250, max(2, -skip)))
        skip += waits[-1]
    first, last = [], [None] * 8
    body = [bytes([n, 0]) for n in waits]
    for i, (n, row) in enumerate(s.ticks):
        d = min(n - 2, skip)
        skip -= d
        ev, count = b"", 0
        for c, (a, step, vol) in enumerate(row):
            f, e = 0, b""
            if a:
                f, e = 8, struct.pack("<BH", *a)
            old = last[c] if i != s.loop else None
            if old is None or old[0] != step:
                f |= 16
                e += struct.pack("<HB", step & 0xFFFF, step >> 16)
            if old is None or old[1] != vol:
                f |= 32
                e += bytes([vol])
            last[c] = (step, vol)
            if f:
                ev += bytes([c | f]) + e
                count += 1
        assert 2 <= n - d < 256
        body.append(bytes([n - d, count]) + ev)
    notes, loop, at = bytearray(), 0, s.loop + len(waits)
    for i, t in enumerate(body):
        if len(notes) % 65536 + len(t) > 65530:
            notes.append(1)
            notes += bytes(-len(notes) % 65536)
        if i == at:
            loop = len(notes)
            assert loop < 65536
        notes += t
    notes.append(0)
    text = "%s: %.1f s, %d samples of %d KB, notes %d KB; %.1f dB louder than its peaks allow, taken back %.1f dB at most, loudness %.0f of 127%s" % (
        name, sum(lens) / xm.RATE, len(s.smp), sum(len(y) for y, _, _ in s.smp) >> 10, len(notes) >> 10, db, -20 * np.log10(g.min()), rms,
        ", %d volumes too high" % over if over else "")
    return dict(samples=[(y.tobytes(), e, l) for y, e, l in s.smp], notes=bytes(notes), loop=loop, secs=sum(lens) / xm.RATE, text=text, ticks=s.ticks)


def song(gb):
    """None: Geometry Dash Advance has no such song"""
    if gb not in MODULES:
        return None
    name = MODULES[gb]
    key = hashlib.sha256((ROOT / "ws" / "music" / (name + ".xm")).read_bytes() + Path(__file__).read_bytes() + Path(xm.__file__).read_bytes()).digest()
    f = OUT / ("music_%s.bin" % name)
    if f.exists():
        d = f.read_bytes()
        if d[:32] == key:
            return pickle.loads(d[32:])
    OUT.mkdir(parents=True, exist_ok=True)
    r = convert(name)
    f.write_bytes(key + pickle.dumps(r))
    return r


if __name__ == "__main__":
    with ProcessPoolExecutor(5) as ex:
        for r in ex.map(song, sys.argv[1:] or MODULES):
            print(r["text"], flush=True)
