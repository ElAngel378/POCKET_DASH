"""The songs for this console's sound chip, a stereo relative of the Game Gear's: a side has volumes of its own, the left one the tones,
the right one the noise (with a pitch of its own). They are music/NeoGeoPocket/*.fur (made by fur_ngpc.py, then to be edited by hand), played
by Furnace ($FURNACE); songs without one there are the Game Gear's (ngpc/music/mu_songs.*, made by its gg/tools/songs.py).

A song: per frame how many pairs of bytes, then the pairs (left, right); 0xFE: over, 0xFF: from the loop on again.
A frame here is one of the Game Boy's (59.73 a second), so that song and level stay together."""
import hashlib
import json
import os
import pickle
import re
import struct
import subprocess
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FURS = ROOT / "music" / "NeoGeoPocket"
FURNACE = Path(os.environ.get("FURNACE", ROOT.parent / "fur2gb" / ".build" / "furnace-0682-build" / "furnace.exe"))
CACHE = ROOT / "ngpc" / "gen" / "songs"
MUSIC = Path(__file__).resolve().parents[1] / "music"
GG_CLOCK, CLOCK = 3579545, 3072000
GG_RATE, GB_RATE = 3579545 / 59736, 4194304 / 70224


def frames(raw, bank, at):
    """[(place, [bytes])] of the Game Gear's stream, whether it ends in a loop is known from its table"""
    out, p = [], bank * 16384 + at
    while raw[p] != 0x7E:
        if raw[p] == 0x7F:
            p = (p // 16384 + 1) * 16384
            continue
        q, n, pan = p, raw[p], None
        p += 1
        if n & 0x80:
            pan = raw[p]
            p += 1
        n &= 0x7F
        out.append((q, pan, raw[p:p + n]))
        p += n
    return out


def from_gg(raw, bank, at, lbank, lat):
    """-> (the chip's states a frame, the loop's frame or None)"""
    fr = frames(raw, bank, at)
    loop = next((i for i, f in enumerate(fr) if f[0] == lbank * 16384 + lat), None) if lbank >= 0 else None
    tone, vol, ctrl, pan, latch, hit = [1] * 3, [15] * 4, 7, 0xFF, 0, False
    # the state after each frame here: some take two of the Game Gear's
    n = round(len(fr) * GB_RATE / GG_RATE)
    states, i = [], 0
    for k in range(n):
        hit = False
        while i < len(fr) and i <= k * GG_RATE / GB_RATE:
            _, p, regs = fr[i]
            pan = pan if p is None else p
            for v in regs:
                if v & 0x80:
                    latch = v >> 4 & 7
                    r = latch >> 1
                    if latch & 1:
                        vol[r] = v & 15
                    elif r == 3:
                        ctrl, hit = v & 7, True
                    else:
                        tone[r] = tone[r] & 0x3F0 | v & 15
                elif latch & 1:
                    vol[latch >> 1] = v & 15
                elif latch >> 1 == 3:
                    ctrl, hit = v & 7, True
                else:
                    tone[latch >> 1] = tone[latch >> 1] & 15 | (v & 63) << 4
            i += 1
        N = tone[2] if ctrl & 3 == 3 else 16 << (ctrl & 3)
        side = lambda s: [15 if not pan >> (c + s) & 1 else vol[c] for c in range(4)]
        # (its buzz repeats after 15 steps, the Game Gear's after 16)
        states.append(([max(1, min(1023, round(t * CLOCK / GG_CLOCK))) for t in tone], side(4), side(0),
                       ctrl >> 2 & 1, max(1, min(1023, round(N * CLOCK / GG_CLOCK * (1 if ctrl & 4 else 16 / 15)))), hit))
    return states, None if loop is None else min(n - 1, round(loop * GB_RATE / GG_RATE))


def ends():
    """{song: ticks after which it stops, 0: it loops or ends by itself}"""
    h = (ROOT / "include" / "furnace_songs.h").read_text()
    ids = {int(v): n.lower() for n, v in re.findall(r"#define FUR_([A-Z0-9_]+) (\d+)\n", h) if n not in ("NUM_SONGS", "CODE_BANK")}
    return {ids[i]: int(v) for i, v in enumerate(re.search(r"#define FUR_SONG_ENDS \{ (.*?) \}", h).group(1).split(","))}


def from_fur(fur, end):
    """the same from Furnace's register log; a frame has what was written last before its end"""
    CACHE.mkdir(parents=True, exist_ok=True)
    vgm = CACHE / (fur.stem + ".vgm")
    subprocess.run([str(FURNACE), "-loops", "0", "-vgmout", str(vgm), str(fur)], capture_output=True, timeout=100)
    d = vgm.read_bytes()                                # (missing: Furnace could not play it)
    vgm.unlink()
    total, at, looped, hz = struct.unpack_from("<III", d, 0x18) + struct.unpack_from("<I", d, 0x24)
    loop = (total - looped) / 44100 if at and looped and not end else None
    length = end / struct.unpack_from("<f", zlib.decompress(fur.read_bytes()), 44)[0] if end else total / 44100
    p, t, n = 0x34 + struct.unpack_from("<I", d, 0x34)[0], 0, round(length * GB_RATE)
    ev = [[] for _ in range(n)]
    while d[p] != 0x66:
        c = d[p]
        if c in (0x30, 0x50):                           # right, left
            ev[min(n - 1, int(t * GB_RATE / 44100))].append((c == 0x30, d[p + 1]))
            p += 2
        elif c == 0x61:
            t += d[p + 1] | d[p + 2] << 8
            p += 3
        elif c in (0x62, 0x63):
            t += 735 if c == 0x62 else 882
            p += 1
        else:
            assert 0x70 <= c <= 0x7F, hex(c)
            t += (c & 15) + 1
            p += 1
    tone, vol, latch, ctrl, states = [[1] * 3, [1] * 3], [[15] * 4, [15] * 4], [0, 0], 7, []
    for fr in ev:
        hit = False
        for s, v in fr:
            if v & 0x80:
                latch[s] = v >> 4 & 7
            r = latch[s] >> 1
            if latch[s] & 1:
                vol[s][r] = v & 15
            elif r == 3:
                if s:
                    ctrl, hit = v & 7, True
            elif v & 0x80:
                tone[s][r] = tone[s][r] & 0x3F0 | v & 15
            else:
                tone[s][r] = tone[s][r] & 15 | (v & 63) << 4
        states.append(([max(1, x) for x in tone[0]], vol[0][:], vol[1][:], ctrl >> 2 & 1, max(1, tone[1][2]), hit))
    return states, None if loop is None else min(n - 1, round(loop * GB_RATE))


def deep(states, hz, octs):
    """The bass's real octave under square 3 whenever no drum sounds: the noise channel's tone (a pulse of 1 / 15)"""
    out = []
    for f, s in enumerate(states):
        t, l, r, white, N, hit = s
        k = octs[min(len(octs) - 1, int((f + 1) / GB_RATE * hz))]
        if l[3] + r[3] == 30 and k and l[2] + r[2] < 30:
            s = t, l[:3] + [l[2]], r[:3] + [r[2]], 0, max(1, min(1023, round(t[2] * 2 ** k / 15))), False
        out.append(s)
    return out


def apart(states):
    """Two squares on the same period can cancel out: one of them a little beside it, about 7 cents. On high notes a step of the chip is
    more than that: one step as long as it is under 20 cents, above that they stay equal"""
    for s in states:
        t, l, r = s[:3]
        for a, b in ((0, 1), (0, 2), (1, 2)):
            if t[a] == t[b] >= 87 and min(l[a], r[a]) < 15 and min(l[b], r[b]) < 15:
                t[a] -= max(1, round(t[a] * .004))
    return states


def pack(states, lk):
    """-> (bytes, where the loop starts or None, frames)"""
    n = len(states)
    out, start, was = bytearray(), None, None
    for k, (t, l, r, white, N, hit) in enumerate(states):
        if k == lk:
            start, was = len(out), None                 # (everything again: the end came before it)
        L, R = [], []
        for c in range(3):
            if (was is None or was[0][c] != t[c]) and l[c] + r[c] < 30:
                L += [0x80 | c << 5 | t[c] & 15, t[c] >> 4]
            elif was:
                t[c] = was[0][c]                        # (not heard: later)
            else:
                t[c] = None
        for side, v, w in ((L, l, 1), (R, r, 2)):
            for c in range(4):
                if was is None or was[w][c] != v[c]:
                    side.append(0x90 | c << 5 | v[c])
        if l[3] + r[3] < 30:
            if was is None or was[4] != N:
                R += [0xC0 | N & 15, N >> 4]
            if was is None or was[3] != white or hit:
                R.append(0xE3 | white << 2)
        elif was:
            white, N = was[3], was[4]
        else:
            white = N = None
        m = max(len(L), len(R))
        assert m < 100
        L += [0xF0 | l[3]] * (m - len(L))               # (nothing new for a side: a volume it has)
        R += [0xF0 | r[3]] * (m - len(R))
        out.append(m)
        for a, b in zip(L, R):
            out += bytes((a, b))
        was = (t, l, r, white, N)
    out.append(0xFE if start is None else 0xFF)
    return bytes(out), start, n


def one(name, fur, end, gg):
    if not fur:
        return pack(*gg())
    low = os.environ.get("DEEP_BASS", "1") != "0"
    key = hashlib.sha256(fur.read_bytes() + Path(__file__).read_bytes() + b"%d" % end + b"%d" % low).hexdigest()[:24]
    f = CACHE / (fur.stem + "_" + key + ".pkl")
    if not f.exists():
        states, loop = from_fur(fur, end)
        if low:
            import fur_ngpc
            states = deep(states, *fur_ngpc.octaves(fur.stem))
        out = pack(apart(states), loop)
        f.write_bytes(pickle.dumps(out))
    return pickle.loads(f.read_bytes())


def songs():
    raw, at, end = (MUSIC / "mu_songs.bin").read_bytes(), json.loads((MUSIC / "mu_songs.json").read_text()), ends()
    furs = {re.sub(r"[^a-z0-9]", "", f.stem.lower()): f for f in FURS.glob("*.fur")}
    with ThreadPoolExecutor(4) as ex:
        out = ex.map(lambda x: one(x[0], furs.get(x[0]), end[x[0]], lambda: from_gg(raw, *x[1])), at.items())
        return dict(zip(at, out))


if __name__ == "__main__":
    for n, (d, l, k) in songs().items():
        print(n, len(d), "bytes, loop", l, "%.1f s" % (k / GB_RATE))
