"""A Furnace TIA song (.fur) -> what each channel's registers are per frame -> the 2600 player's bytes.

Furnace plays the song itself (its TIunA export lists every register change), so all its effects and macros
work. The song must run at 60 Hz (one tick a frame) without "software pitch".

Stream of a channel: 0VVVVWWW            volume V for W+1 frames
                     1VVVVWWW PP         the same with a new sound: PP = index of (AUDC, AUDF)
                     80 40+N             phrase N (two levels; up to 176),  80 FE its end,  80 FD start over
"""
import os
import re
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FURNACE = Path(os.environ.get("FUR2GB_FURNACE", REPO.parent / "fur2gb/.build/furnace-0682-build/furnace.exe"))
PAIRS, PHRASES = 64, 176
LENGTHS = (*range(2, 13), 14, 16, 20, 24, 28, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 400)


def frames(fur):
    """[[(AUDC, AUDF, AUDV) per frame] for both channels]"""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "song.asm"
        r = subprocess.run([str(FURNACE), "-romout", str(out), "-romconf", "firstBankSize=768", str(fur)],
                           capture_output=True, text=True, errors="replace")
        if not out.exists():
            raise SystemExit(f"{fur}: Furnace could not export it\n{r.stdout[-800:]}{r.stderr[-800:]}")
        text = out.read_text()
    res = []
    for part in re.split(r"twin_ch[01]\n", text)[1:]:
        b = b"".join(bytes.fromhex(h) for h in re.findall(r'\.text x"([0-9a-f]+)"', part))
        c = f = v = 0
        wait, p, reg = 1, 0, []
        while p < len(b):
            x = b[p]
            p += 1
            if x == 0xE0:
                break
            if x == 0xC0:                                # its bank ends
                continue
            if x == 0x3E:
                p += 1
            elif x == 0x3F:
                wait, p = b[p] + 1, p + 1
            elif 0x40 <= x < 0x60:
                d = x & 31
                f += (d + 1 if d < 16 else -(d - 15))
            elif 0x60 <= x < 0x80:
                f, p = (x & 31) << 8 | b[p], p + 1
            elif x >= 0x80:
                k = (x >> 6 & 1) + (x >> 5 & 1) + (x >> 4 & 1)
                lo, w2 = x & 15, 0
                if k >= 2:
                    w2, p = b[p], p + 1
                vals = [lo, w2 & 15, w2 >> 4]
                if x & 0x40:
                    v = v + vals.pop(0) & 15
                if x & 0x20:
                    c = vals.pop(0)
                if x & 0x10:
                    wait = vals.pop(0) + 1
                reg += [(c, f >> 8, v)] * wait
            else:
                raise SystemExit(f"{fur}: unknown export byte {x:02x}")
        res.append(reg)
    n = max(map(len, res))
    return [r + [(0, 0, 0)] * (n - len(r)) for r in res]


def events(reg, pairs):
    out, last, t = [], None, 0
    while t < len(reg):
        c, f, v = reg[t]
        n = 1
        while n < 8 and t + n < len(reg) and (reg[t + n] == reg[t] or v == 0 == reg[t + n][2]):
            n += 1
        b = v << 3 | n - 1
        if v and (c, f) != last:                         # a silent channel keeps its sound
            last = c, f
            if last not in pairs:
                pairs.append(last)
            out.append(bytes((0x80 | b, pairs.index(last))))
        else:
            out.append(bytes((b,)))
        t += n
    return out


def pack(regs, base, pairs=None, first=0):
    """(pairs, start addresses, phrase addresses, stream) for an address the stream is put at. A second song in the same
    bank: with the first one's pairs and number of phrases; it starts over by phrases that are its channels"""
    again = pairs is not None
    pairs = pairs if again else []
    seqs = [events(r, pairs) for r in regs]
    if len(pairs) > PAIRS:
        raise SystemExit(f"{len(pairs)} different sounds, only {PAIRS} fit")
    subs, inner = [], False                              # long repeats first; then short ones, also inside those
    while len(subs) < PHRASES:                           # the repeat that saves the most becomes a phrase
        best = (0 if inner else 60,)
        for n in LENGTHS:
            at = {}
            for s, q in enumerate(seqs):
                for i in range(len(q) - n + 1):
                    w = tuple(q[i:i + n])
                    if any(isinstance(x, int) for x in w):
                        continue
                    a = at.setdefault(w, [])
                    if not a or a[-1][0] != s or a[-1][1] + n <= i:
                        a.append((s, i))
            for w, a in at.items():
                save = (len(a) - 1) * sum(map(len, w)) - 2 * len(a) - 4
                if save > best[0]:
                    best = save, w, a
        if len(best) == 1:
            if inner:
                break
            inner = True
            outer = len(subs)
            seqs += [list(w) for w in subs]
            continue
        _, w, a = best
        for s, i in reversed(a):
            seqs[s][i:i + len(w)] = [len(subs)]
        subs.append(w)
    if inner:
        subs[:outer] = seqs[len(regs):]
        seqs = seqs[:len(regs)]
    code = lambda q: b"".join(bytes((0x80, 0x40 + first + x)) if isinstance(x, int) else x for x in q)
    addr, data = [], bytearray()
    for w in subs:
        addr.append(base + len(data))
        data += code(w) + b"\x80\xfe"
    starts = []
    for q in seqs:
        starts.append(base + len(data))
        data += code(q)
        data += bytes((0x80, 0x40 + first + len(addr))) if again else b"\x80\xfd"
        if again:
            addr.append(starts[-1])
    assert first + len(addr) <= PHRASES
    return pairs, starts, addr, bytes(data)
