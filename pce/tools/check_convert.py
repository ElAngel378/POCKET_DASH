#!/usr/bin/env python3
"""Compare converted songs with their originals, tick by tick, as Furnace itself plays them.

    python pce/tools/check_convert.py music/Furnace/DryOut.fur ... [-c pce/music] [-v]

Pitch comes from the register writes of a VGM export, loudness from per-channel renders. Per
channel it prints the share of audible ticks that match, and with -v the first places that do not.
"""
import argparse
import hashlib
import math
import os
import struct
import subprocess
import tempfile
import wave
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np

from furfile_gb import Song

REPO = Path(__file__).resolve().parents[2]
FURNACE = Path(os.environ.get("FUR2GB_FURNACE",
                              REPO.parent / "fur2gb/.build/furnace-0682-build/furnace.exe"))
MSYS = r"C:\msys64\ucrt64\bin"
CHMAP = (0, 1, 2, 4)
CACHE = REPO / ".cache/pce_check"
NAMES = ("pulse1", "pulse2", "wave", "noise")


def furnace(*args):
    env = dict(os.environ, PATH=MSYS + os.pathsep + os.environ["PATH"])
    subprocess.run([str(FURNACE), "-loops", "0", *map(str, args)], capture_output=True, timeout=300, env=env)


def writes(path):
    """(second, register, value) of a VGM's GB or PCE writes"""
    d = path.read_bytes()
    p, t, out = 0x34 + struct.unpack_from("<I", d, 0x34)[0], 0, []
    while p < len(d):
        c = d[p]
        if c == 0x66:
            break
        if c == 0x61:
            t += struct.unpack_from("<H", d, p + 1)[0]
            p += 3
        elif c in (0x62, 0x63):
            t += 735 if c == 0x62 else 882
            p += 1
        elif 0x70 <= c < 0x80:
            t += (c & 15) + 1
            p += 1
        elif c in (0xB3, 0xB9):
            out.append((t / 44100, d[p + 1], d[p + 2]))
            p += 3
        elif c == 0x67:
            p += 7 + struct.unpack_from("<I", d, p + 3)[0]
        else:
            p += 3 if c >= 0xA0 and c < 0xC0 else 2 if 0x30 <= c < 0x60 else 4 if c < 0xE0 else 5
    return out


def pitches(path, hz, n, pce):
    """[tick][channel] Hz; a PCE noise channel in noise mode has none (0)"""
    f, regs, sel, k, w = np.zeros((n, 4)), {}, 0, 0, writes(path)
    bend, due = None, 0.0
    for t in range(n):
        while k < len(w) and w[k][0] <= (t + 0.6) / hz:
            _, a, v = w[k]
            k += 1
            if pce:
                if a == 0:
                    sel = v & 7
                regs[sel, a] = v
            else:
                regs[a] = v
                if a == 4 and v & 128:                   # a note on pulse 1 starts its sweep
                    bend, due = regs.get(3, 0) | (v & 7) << 8, w[k - 1][0]
                elif a in (3, 4):
                    bend = None
        if bend is not None:
            step = regs.get(0, 0)
            pace = (step >> 4 & 7) / 128
            while pace and step & 7 and due + pace <= (t + 0.6) / hz and bend < 2048:
                due += pace
                bend += (-1 if step & 8 else 1) * (bend >> (step & 7))
        for c in range(4):
            if pce:
                p = CHMAP[c]
                per = regs.get((p, 2), 0) | (regs.get((p, 3), 0) & 15) << 8
                if per and not (c == 3 and regs.get((p, 7), 0) & 128):
                    f[t, c] = 7159090 / 64 / per
            elif c < 3:
                a = c * 5 + 3
                per = 2048 - (regs.get(a, 0) | (regs.get(a + 1, 0) & 7) << 8)
                if c == 0 and bend is not None:
                    per = max(1, 2048 - bend)
                f[t, c] = (65536 if c == 2 else 131072) / per
    return f


def loudness(folder, stem, chans, hz, n):
    lv = np.zeros((n, 4))
    for c, p in enumerate(chans):
        with wave.open(str(folder / f"{stem}_c{p + 1:02d}.wav")) as w:
            sr, nc = w.getframerate(), w.getnchannels()
            x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float).reshape(-1, nc).mean(1)
        spt = sr / hz
        a = (np.arange(n) * spt).astype(int)
        b = np.minimum((np.arange(n) * spt + max(spt, sr * 0.02)).astype(int), len(x))
        s1, s2 = (np.concatenate(([0.0], np.cumsum(v))) for v in (x, x * x))
        m = np.maximum(b - a, 1)
        lv[:, c] = np.sqrt(np.maximum((s2[b] - s2[a]) / m - ((s1[b] - s1[a]) / m) ** 2, 0))
    return lv


def measure(path, tag, hz):
    """(seconds, pitches, loudness) of a song; cached by its content"""
    key = hashlib.sha256(path.read_bytes() + Path(__file__).read_bytes()).hexdigest()[:20]
    hit = CACHE / f"{key}.npz"
    if hit.exists():
        z = np.load(hit)
        return float(z["sec"]), z["f"], z["l"]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with ThreadPoolExecutor(2) as two:
            list(two.map(lambda a: furnace(*a), [("-vgmout", tmp / "x.vgm", path),
                                                 ("-outmode", "perchan", "-output", tmp / "x.wav", path)]))
        with wave.open(str(tmp / "x_c01.wav")) as w:
            sec = w.getnframes() / w.getframerate()
        n = int(sec * hz) - 2
        f = pitches(tmp / "x.vgm", hz, n, tag == "pce")
        lv = loudness(tmp, "x", CHMAP if tag == "pce" else range(4), hz, n)
    CACHE.mkdir(parents=True, exist_ok=True)
    np.savez(hit, sec=sec, f=f, l=lv)
    return sec, f, lv


def check(args):
    src, conv = args
    s = Song(src)
    a, fa, la = measure(src, "gb", s.hz)
    b, fb, lb = measure(conv, "pce", s.hz)
    n = min(len(fa), len(fb))
    fa, la, fb, lb = fa[:n], la[:n], fb[:n], lb[:n]
    top = la.max() or 1
    gain = np.median([lb[t, c] / la[t, c] for c in range(2) for t in range(n)
                      if la[t, c] > top / 4 and lb[t, c] > 0] or [1])
    da, db = (20 * np.log10(np.maximum(x, 1e-9) / top) for x in (la, lb / gain))
    lines, bad = [], []
    for c in range(4):
        loud = da[:, c] > -30
        either = loud | (db[:, c] > -30)
        if not either.any():
            lines.append(f"{NAMES[c]:>7}: silent")
            continue
        diff = np.abs(np.maximum(da[:, c], -30) - np.maximum(db[:, c], -30))
        ok = diff[either] < 3
        text = f"{NAMES[c]:>7}: volume {100 * ok.mean():5.1f} % (median off {np.median(diff[either]):.1f} dB)"
        off = either & (diff >= 3)
        bad += [(t, c, f"{da[t, c]:.0f} dB -> {db[t, c]:.0f} dB") for t in np.flatnonzero(off)[:400]]
        if c < 3:
            both = loud & (db[:, c] > -30)
            cents = 1200 * np.abs(np.log2(np.maximum(fb[:, c], 1) / np.maximum(fa[:, c], 1)))
            ok = cents[both] < 35
            text += f", pitch {100 * ok.mean():5.1f} % (median off {np.median(cents[both]):.0f} cents)"
            bad += [(t, c, f"{fa[t, c]:.0f} Hz -> {fb[t, c]:.0f} Hz")
                    for t in np.flatnonzero(both & (cents >= 35))[:400]]
        lines.append(text)
    return src.stem, a, b, lines, bad, s


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("songs", nargs="+", type=Path)
    ap.add_argument("-c", "--converted", type=Path, default=REPO / "pce/music")
    ap.add_argument("-j", "--jobs", type=int, default=max(1, min(8, (os.cpu_count() or 2) * 2 // 3)))
    ap.add_argument("-v", "--verbose", type=int, nargs="?", const=8, default=0, help="misses to show per channel")
    a = ap.parse_args()
    with ProcessPoolExecutor(a.jobs) as pool:
        for stem, la, lb, lines, bad, s in pool.map(check, [(f, a.converted / f.name) for f in a.songs]):
            print(f"{stem} ({la:.1f} s, converted {lb:.1f} s)" + ("" if abs(la - lb) < 0.1 else "  LENGTH DIFFERS"))
            for x in lines:
                print("   ", x)
            for c in range(4):
                for t, _, what in [b for b in bad if b[1] == c][::max(1, sum(b[1] == c for b in bad) // max(1, a.verbose))][:a.verbose]:
                    row = t / (s.s1 * (s.timebase + 1))
                    print(f"        {NAMES[c]} tick {t} (about order {int(row // s.plen):02X} row {int(row % s.plen)}): {what}")


if __name__ == "__main__":
    main()
