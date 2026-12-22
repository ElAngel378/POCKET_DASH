#!/usr/bin/env python3
"""How hard is each Furnace song to play on the Game Gear's SN76489? (no conversion, just counts)

Replays every converted song in music/Furnace/converted through fur2gb's player model (the exact
Game Boy register writes per tick), runs a small model of the GB APU (triggers, envelopes incl.
zombie writes, length, sweep, DACs) and reports, per song, in % of the ticks where anything sounds:

  low     a tonal voice below 109.3 Hz (the GG square's lowest note), per GB channel
  low+drm a low voice while the noise channel sounds (both want the GG noise channel)
  2low    two low voices at once (only one can be periodic-noise bass)
  3+low   three tonal voices with one low (noise bass needs square 2 silent: one voice too many)
  duty    pulse time spent at 12.5 % / 25 %-75 % (lost on the GG, which only has 50 %)
  nz7     noise time in the GB's 7-bit ("metallic") mode
  hits    noise triggers per second, and their median length in ticks

Usage: python tools/gg_music_analyse.py [song-name-filter]
"""
import hashlib
import os
import pickle
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FUR2GB = Path(os.environ.get("FUR2GB_DIR") or ROOT.parent / "fur2gb")
sys.path.insert(0, str(FUR2GB / "tools"))
from fur2gb import PlayerModel  # noqa: E402

SRC = ROOT / "music" / "Furnace"
CACHE = SRC / "converted"
GG_LOWEST = 3579545 / 32 / 1023      # 109.3 Hz


class Env:
    """Volume envelope of a pulse / noise channel (NRx2), stepped at 64 Hz."""

    def __init__(self):
        self.nrx2 = 0
        self.vol = 0
        self.timer = 0
        self.running = False

    def write(self, v, on):
        old = self.nrx2
        if on:   # zombie mode (DMG/CGB behaviour Furnace relies on for volume changes)
            if (old & 7) == 0 and self.running:
                self.vol += 1
            elif not (old & 8):
                self.vol += 2
            if (old ^ v) & 8:
                self.vol = 16 - self.vol
            self.vol &= 15
        self.nrx2 = v

    def trigger(self):
        self.vol = self.nrx2 >> 4
        self.timer = self.nrx2 & 7
        self.running = (self.nrx2 & 7) != 0

    def step(self):   # 64 Hz
        p = self.nrx2 & 7
        if not p or not self.running:
            return
        self.timer -= 1
        if self.timer <= 0:
            self.timer = p
            if self.nrx2 & 8:
                if self.vol < 15:
                    self.vol += 1
                else:
                    self.running = False
            elif self.vol > 0:
                self.vol -= 1
            else:
                self.running = False


class APU:
    def __init__(self):
        self.r = [0] * 0x40
        self.on = [False] * 4
        self.env = [Env(), Env(), None, Env()]
        self.len = [0] * 4
        self.sweep_t = 0
        self.t = 0.0      # seconds, for the 64/128/256 Hz frame sequencer
        self.seq = 0

    def freq_reg(self, ch):
        b = 0x10 + 5 * ch
        return self.r[b + 3] | (self.r[b + 4] & 7) << 8

    def write(self, a, v):
        if a == 0x26:
            if not v & 0x80:
                self.on = [False] * 4
            self.r[a] = v
            return
        old = self.r[a]
        self.r[a] = v
        if 0x10 <= a < 0x24:
            ch, n = divmod(a - 0x10, 5)
            if ch == 2:
                if n == 0 and not v & 0x80:
                    self.on[2] = False
                if n == 1:
                    self.len[2] = 256 - v
            else:
                if n == 1:
                    self.len[ch] = 64 - (v & 63)
                if n == 2:
                    self.r[a] = old
                    self.env[ch].write(v, self.on[ch])
                    self.r[a] = v
                    if not v & 0xF8:
                        self.on[ch] = False
            if n == 4 and v & 0x80:
                dac = (self.r[0x1A] & 0x80) if ch == 2 else (self.r[0x12 + 5 * ch] & 0xF8)
                self.on[ch] = bool(dac)
                if self.len[ch] == 0:
                    self.len[ch] = 256 if ch == 2 else 64
                if ch != 2:
                    self.env[ch].trigger()
                if ch == 0:
                    self.sweep_t = (self.r[0x10] >> 4) & 7

    def advance(self, dt):
        self.t += dt
        while self.t >= 1 / 512:
            self.t -= 1 / 512
            self.seq = (self.seq + 1) & 7
            if self.seq % 2 == 0:     # 256 Hz length
                for ch in range(4):
                    if self.r[0x14 + 5 * ch] & 0x40 and self.len[ch] > 0:
                        self.len[ch] -= 1
                        if self.len[ch] == 0:
                            self.on[ch] = False
            if self.seq in (2, 6):    # 128 Hz sweep
                p = (self.r[0x10] >> 4) & 7
                if p and self.on[0]:
                    self.sweep_t -= 1
                    if self.sweep_t <= 0:
                        self.sweep_t = p
                        f = self.freq_reg(0)
                        d = f >> (self.r[0x10] & 7)
                        f = f - d if self.r[0x10] & 8 else f + d
                        if f > 2047:
                            self.on[0] = False
                        elif self.r[0x10] & 7:
                            self.r[0x13] = f & 0xFF
                            self.r[0x14] = (self.r[0x14] & ~7) | f >> 8
            if self.seq == 7:         # 64 Hz envelope
                for e in (self.env[0], self.env[1], self.env[3]):
                    e.step()

    def voices(self):
        """[(ch, hz or None for noise, volume 0..15, duty or noise mode)] of the channels that sound"""
        out = []
        if not self.r[0x26] & 0x80:
            return out
        pan = self.r[0x25]
        for ch in range(4):
            if not self.on[ch] or not (pan >> ch) & 0x11:
                continue
            if ch == 2:
                vol = (0, 15, 8, 4)[(self.r[0x1C] >> 5) & 3]
                hz = 65536 / (2048 - self.freq_reg(2))
                extra = None
            elif ch == 3:
                vol = self.env[3].vol
                hz = None
                extra = (self.r[0x22] >> 3) & 1   # 1 = 7-bit noise
            else:
                vol = self.env[ch].vol
                hz = 131072 / (2048 - self.freq_reg(ch))
                extra = self.r[0x11 + 5 * ch] >> 6
            if vol:
                out.append((ch, hz, vol, extra))
        return out


def analyse(song, name):
    m = PlayerModel(song["chunks"], song["entries"], song["waves"], song["hz"], song["anticlick"])
    apu = APU()
    dt = 1 / song["hz"]
    n = song["ticks"]
    c = dict(active=0, low=[0, 0, 0], low_drum=0, two_low=0, three_low=0, pulse=0, duty12=0,
             duty25=0, noise=0, nz7=0, low_hz=[])
    hits, hit_len, cur = 0, [], None
    for _ in range(n):
        noise_trig = False
        for a, v in m.tick():
            if a == 0x23 and v & 0x80:
                noise_trig = True
            apu.write(a, v)
        vs = apu.voices()
        tonal = [x for x in vs if x[0] != 3]
        noise = any(x[0] == 3 for x in vs)
        if noise_trig:
            hits += 1
            if cur is not None:
                hit_len.append(cur)
            cur = 0
        if cur is not None:
            if noise:
                cur += 1
            else:
                hit_len.append(cur)
                cur = None
        if not vs:
            apu.advance(dt)
            continue
        c["active"] += 1
        lows = [x for x in tonal if x[1] < GG_LOWEST]
        for x in lows:
            c["low"][x[0]] += 1
            c["low_hz"].append(x[1])
        if lows and noise:
            c["low_drum"] += 1
        if len(lows) >= 2:
            c["two_low"] += 1
        if lows and len(tonal) >= 3:
            c["three_low"] += 1
        for x in tonal:
            if x[0] < 2:
                c["pulse"] += 1
                if x[3] == 0:
                    c["duty12"] += 1
                elif x[3] in (1, 3):
                    c["duty25"] += 1
        if noise:
            c["noise"] += 1
            if any(x[0] == 3 and x[3] for x in vs):
                c["nz7"] += 1
        apu.advance(dt)
    c["hits_s"] = hits / (n * dt)
    c["hit_med"] = statistics.median(hit_len) if hit_len else 0
    c["secs"] = n * dt
    return c


def songs(flt):
    for fur in sorted(SRC.glob("*.fur")):
        if flt and flt.lower() not in fur.name.lower():
            continue
        key = hashlib.sha256(fur.read_bytes()).hexdigest()[:24]
        hit = sorted(CACHE.glob(key + "_*.pkl"))
        if not hit:
            print(f"{fur.stem}: not converted yet (build once to convert it)")
            continue
        d = pickle.loads(hit[-1].read_bytes())
        if "song" not in d:
            print(f"{fur.stem}: skipped by the converter ({d.get('skip', '')[:50]})")
            continue
        yield fur.stem, d["song"]


def main():
    flt = sys.argv[1] if len(sys.argv) > 1 else ""
    pct = lambda a, b: f"{100 * a / b:5.1f}" if b else "    -"   # noqa: E731
    print(f"{'song':24} {'Hz':>5} {'low:P1':>6} {'P2':>5} {'W':>5} {'low+drm':>7} {'2low':>5} "
          f"{'3+low':>5} {'d12':>5} {'d25':>5} {'nz7':>5} {'hit/s':>5} {'hitlen':>6} {'lowest':>7}")
    tot = None
    for name, song in songs(flt):
        c = analyse(song, name)
        a = c["active"]
        lowest = f"{min(c['low_hz']):6.1f}" if c["low_hz"] else "     -"
        print(f"{name[:24]:24} {song['hz']:5.1f} {pct(c['low'][0], a)} {pct(c['low'][1], a)} "
              f"{pct(c['low'][2], a)} {pct(c['low_drum'], a):>7} {pct(c['two_low'], a)} "
              f"{pct(c['three_low'], a)} {pct(c['duty12'], c['pulse'])} {pct(c['duty25'], c['pulse'])} "
              f"{pct(c['nz7'], c['noise'])} {c['hits_s']:5.1f} {c['hit_med']:6.0f} {lowest:>7}",
              flush=True)


if __name__ == "__main__":
    main()
