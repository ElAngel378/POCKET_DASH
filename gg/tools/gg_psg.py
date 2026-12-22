"""The Game Gear's SN76489 in numpy (a song of minutes in a second or two), and a comparison of a
converted stream with the Game Boy song Furnace renders.

    python gg/tools/gg_psg.py [song ...]      numbers per song: loudness per band, distance, drum onsets

Tones and noise are integrated exactly over each output sample, so high rates don't alias."""
import sys
import wave
from pathlib import Path

import numpy as np
from scipy import signal

CLOCK = 3579545
FRAME_RATE = CLOCK / (228 * 262)
RATE = 44100
VOL = np.array([10 ** (-2 * i / 20) for i in range(15)] + [0.0])


def _lfsr(white):
    x, out = 0x8000, []
    for _ in range(57337 if white else 16):
        out.append(x & 1)
        fb = ((x & 1) ^ (x >> 3 & 1)) if white else (x & 1)
        x = (x >> 1) | (fb << 15)
    return np.array(out, float)


SEQ = {w: _lfsr(w) for w in (0, 1)}
CUM = {w: np.concatenate([[0], np.cumsum(s)]) for w, s in SEQ.items()}


def _noise_int(w, x):
    """Integral of the LFSR's output from its reset to x shifts"""
    s, c = SEQ[w], CUM[w]
    q, r = np.divmod(x, len(s))
    i = np.minimum(r.astype(np.int64), len(s) - 1)
    return q * c[-1] + c[i] + (r - i) * s[i]


def registers(chunks):
    """Per frame: tone[3], att[4], noise mode, pan, frames where the noise register was written"""
    n = len(chunks)
    T, A = np.ones((n, 3), int), np.full((n, 4), 15)
    N, P, W = np.zeros(n, int), np.zeros(n, int), np.zeros(n, bool)
    tone, att, mode, latch, pan = [1, 1, 1], [15] * 4, 0, 0, 0xFF
    for f, ch in enumerate(chunks):
        p = 1
        if ch[0] & 0x80:
            pan, p = ch[1], 2
        for b in ch[p:p + (ch[0] & 0x7F)]:
            if b & 0x80:
                latch = b >> 5 & 3
                if b & 0x10:
                    att[latch] = b & 15
                elif latch == 3:
                    mode, W[f] = b & 7, True
                else:
                    tone[latch] = tone[latch] & 0x3F0 | b & 15
            else:
                tone[latch] = (b & 0x3F) << 4 | tone[latch] & 15
        T[f], A[f], N[f], P[f] = tone, att, mode, pan
    return T, A, N, P, W


def render(chunks, solo=None):
    """float stereo at 44.1 kHz; solo: only these channels"""
    T, A, N, P, W = registers(chunks)
    n, sr = len(chunks), RATE * 2
    edge = np.round(np.arange(n + 1) * sr / FRAME_RATE).astype(int)
    fr = np.repeat(np.arange(n), np.diff(edge))
    out = np.zeros((edge[-1], 2))
    for c in range(4):
        if solo is not None and c not in solo:
            continue
        if c < 3:
            step = CLOCK / 16 / np.maximum(T[:, c], 1) / 2 / sr       # periods a sample
            ph = np.concatenate([[0], np.cumsum(step[fr])])
            r = ph % 1
            tri = np.floor(ph) * .5 + np.minimum(r, .5)               # high for the first half
            x = np.diff(tri) / step[fr]
            x = np.where(T[fr, c] <= 1, 1.0, x)
        else:
            div = np.choose(N & 3, [0x10, 0x20, 0x40, np.maximum(T[:, 2], 1)])
            step = CLOCK / 16 / div / 2 / sr                          # shifts a sample
            ph = np.concatenate([[0], np.cumsum(step[fr])])
            start = np.maximum.accumulate(np.where(W, np.arange(n), 0))
            org = ph[edge[start]][fr]                                 # the last reset's phase
            x = np.zeros(len(fr))
            for w in (0, 1):
                m = (N[fr] >> 2 & 1) == w
                x[m] = ((_noise_int(w, ph[1:][m] - org[m]) - _noise_int(w, np.maximum(ph[:-1][m] - org[m], 0)))
                        / step[fr][m])
        x *= VOL[A[fr, c]]
        out[:, 0] += x * (P[fr] >> (4 + c) & 1)
        out[:, 1] += x * (P[fr] >> c & 1)
    out = signal.resample_poly(out, 1, 2, axis=0)
    return highpass(out)


def highpass(x):
    b, a = signal.butter(1, 25 / (RATE / 2), "high")
    return signal.lfilter(b, a, x, axis=0)


def gb_render(wavs, solo=None):
    """The Game Boy song: the sum of Furnace's per-channel renders"""
    tot = None
    for c, p in enumerate(wavs):
        if solo is not None and c not in solo:
            continue
        w = wave.open(str(p))
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float).reshape(-1, w.getnchannels()) / 32768
        assert w.getframerate() == RATE
        tot = x if tot is None else tot + x
    return highpass(tot)


def a_weight(f):
    f2 = np.maximum(f, 1.0) ** 2
    r = 12194 ** 2 * f2 ** 2 / ((f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)) * (f2 + 12194 ** 2))
    return r * 1.2589


def kweight(x):
    """BS.1770's filter (48 kHz coefficients re-made for 44.1 kHz is close enough: same ones)"""
    x = signal.lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285],
                       [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    return signal.lfilter([1, -2, 1], [1, -1.99004745483398, 0.99007225036621], x, axis=0)


def loudness(x):
    k = kweight(x)
    b = (k[:len(k) // 17640 * 17640] ** 2).sum(1).reshape(-1, 17640).mean(1)
    b = b[b > 1e-7]
    b = b[b > b.mean() * .1] if len(b) else np.array([1e-9])
    return 10 * np.log10(b.mean())


FFT, HOP = 2048, 735
EDGES = np.concatenate([[30], 700 * (10 ** (np.linspace(np.log10(1 + 80 / 700), np.log10(1 + 15000 / 700), 40)) - 1)])


def bands(x):
    """Energy per frame in 40 mel bands"""
    m = x.mean(1)
    _, _, Z = signal.stft(m, RATE, nperseg=FFT, noverlap=FFT - HOP, boundary=None)
    E = np.abs(Z) ** 2
    f = np.fft.rfftfreq(FFT, 1 / RATE)
    return np.stack([E[(f >= a) & (f < b)].sum(0) for a, b in zip(EDGES, EDGES[1:])], 1)


def gb_measure(name):
    """(loudness, bands) of the first 90 s of the Game Boy song, cached"""
    import pickle
    wavs = song_wavs(name)
    p = wavs[0].with_name(wavs[0].name.replace("_c01.wav", "_bands90.pkl"))
    if not p.exists():
        x = gb_render(wavs)[:RATE * 90]
        p.write_bytes(pickle.dumps((loudness(x), bands(x).astype("f4"))))
    return pickle.loads(p.read_bytes())


def compare(name, chunks):
    """dict: dB difference per region (GG - GB), distance (0 same), flux correlations; same loudness first"""
    lb, B = gb_measure(name)
    gg = render(chunks[:int(90 * FRAME_RATE)])
    G = bands(gg) * 10 ** ((lb - loudness(gg)) / 10)
    k = min(len(B), len(G))
    B, G = B[:k], G[:k]
    c = np.sqrt(EDGES[1:] * EDGES[:-1])
    reg = {}
    for nm, lo, hi in (("bass", 0, 130), ("low", 130, 400), ("mid", 400, 1500), ("high", 1500, 5000), ("air", 5000, 2e4)):
        m = (c >= lo) & (c < hi)
        reg[nm] = 10 * np.log10(G[:, m].sum() / B[:, m].sum())
    w = a_weight(c) ** 1.0            # (between flat and A: the ear at normal level)
    ref = (B * w).sum(1).mean()
    sb, sg = (B * w / ref + 1e-6) ** .3, (G * w / ref + 1e-6) ** .3
    base = 1e-6 ** .3
    reg["dist"] = np.abs(sb - sg).sum() / (sb - base).sum()
    hi = c >= 2000
    fb, fg = (np.maximum(np.diff(s[:, hi].sum(1)), 0) for s in (sb, sg))
    reg["onset"] = np.corrcoef(fb, fg)[0, 1]
    lo = c < 300
    reg["bassenv"] = np.corrcoef(sb[:, lo].sum(1), sg[:, lo].sum(1))[0, 1]
    return reg


def save(path, x):
    d = (np.clip(x, -1, 1) * 32000).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(d.tobytes())


def song_wavs(name):
    import hashlib
    import gg_from_gb as G
    key = hashlib.sha256((G.gba.SRC / f"{name}.fur").read_bytes()).hexdigest()[:16] + "_l1"
    return [G.RENDERS / f"{key}_c0{c}.wav" for c in range(1, 5)]


def _row(name):
    import gg_songs as S
    from gg_from_gb import gba
    ends = {i: e for i, e in S.game_songs()}
    chunks, _ = S.stream(gba.SRC / f"{name}.fur", ends.get(S.song_ident(name), 0) != 0, False)
    return name, compare(name, chunks)


def table(rows):
    keys = list(rows[0][1])
    print(f"{'':22}" + "".join(f"{k:>8}" for k in keys))
    for n, r in rows:
        print(f"{n[:22]:22}" + "".join(f"{r[k]:8.2f}" for k in keys))
    print(f"{'MEAN':22}" + "".join(f"{np.mean([r[k] for _, r in rows]):8.2f}" for k in keys))


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    sys.path.insert(0, str(Path(__file__).parent))
    import gg_from_gb
    names = [f.stem for f in sorted(gg_from_gb.gba.SRC.glob("*.fur"))]
    if sys.argv[1:]:
        names = [n for n in names if any(a.lower() in n.lower() for a in sys.argv[1:])]
    with ProcessPoolExecutor(6) as ex:
        table(list(ex.map(_row, names)))
