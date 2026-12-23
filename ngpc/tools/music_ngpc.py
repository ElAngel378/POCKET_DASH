"""The songs of the Game Gear version (branch game-gear, music/GameGear/*.fur, made ready by its gg/tools/songs.py: ngpc/music/mu_songs.*)
for this console's sound chip, a stereo relative of the Game Gear's: a side has volumes of its own, the left one the tones, the right one
the noise (with a pitch of its own).

A song: per frame how many pairs of bytes, then the pairs (left, right); 0xFE: over, 0xFF: from the loop on again.
A frame here is one of the Game Boy's (59.73 a second), so that song and level stay together."""
import json
from pathlib import Path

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


def convert(raw, bank, at, lbank, lat):
    """-> (bytes, where the loop starts or None, frames)"""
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
    lk = None if loop is None else min(n - 1, round(loop * GB_RATE / GG_RATE))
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


def songs():
    raw, at = (MUSIC / "mu_songs.bin").read_bytes(), json.loads((MUSIC / "mu_songs.json").read_text())
    return {n: convert(raw, *v) for n, v in at.items()}


if __name__ == "__main__":
    for n, (d, l, k) in songs().items():
        print(n, len(d), "bytes, loop", l, "%.1f s" % (k / GB_RATE))
