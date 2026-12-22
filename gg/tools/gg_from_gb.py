#!/usr/bin/env python3
"""Convert a Game Boy Furnace song into a Game Gear (SN76489) stream - no re-arranging.

The Game Boy song's exact register writes per tick come from fur2gb's player model (the songs
GBDASH has already converted, music/Furnace/converted). A model of the GB APU turns them into
what each channel plays (pitch, volume, panning, duty), then voice rules map that onto the PSG:

  * every tonal voice (pulse 1, pulse 2, wave) at or above 109.3 Hz plays on a square; a wave's
    pitch is the one heard: x2 / x4 ... when its 32 samples hold several cycles or almost all its
    energy sits in those harmonics (wave_info, --wave-share). A mixed wave (even harmonics >= 20 %
    of its energy) also gets a quieter square an octave up when a square is free (--no-layer: off).
    A clone note (layer, bass doubling) that another voice already plays is left out
  * --bass noise (default): the lowest voice below BASS_MAX (G3, 196 Hz; the bass voice keeps it up to 4 semitones above) plays as periodic noise ("thin pulse",
    4 octaves below square 3, which is its pitch and stays silent). A drum hit takes the noise
    channel for its first --attack ticks, then the bass comes back (the drum's tail is lost).
    A second low voice goes up octaves onto a square. If a square is free, the bass is also
    doubled on it (--no-double: off), which keeps it going through drum hits.
  * --bass octave: every low voice goes up octaves onto a square; drums keep the noise channel
  * drums: GB noise -> white noise at the nearest of the 3 fixed rates (always: with square 3's
    exact rate only when it was free, a drum's pitch changed between bars)
  * volume: GB's linear levels -> the PSG's 2 dB steps, plus the GB master volume; pulses at
    12.5 % / 25 % duty are turned down (a 50 % square is louder at the same level), wave voices
    by their wave's loudness, noise bass up (a 1/16 pulse is quieter)
  * panning: copied (both chips have hard left/right per channel)

Output: the per-frame stream format of tools/gg_stream.py (temp_gg/music/gg_music_bank*.c), and
optionally a WAV preview rendered by a small SN76489 model (--wav).

Usage: python tools/gg_from_gb.py <song name> [--bass noise|octave] [--attack N] [--wav out.wav]
"""
import argparse
import math
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
# (next to the repository; a git worktree of it is some folders further down)
os.environ.setdefault("FUR2GB_DIR", str(next((d / "fur2gb" for d in REPO.parents if (d / "fur2gb").is_dir()),
                                              REPO.parent / "fur2gb")))
import gg_music_analyse as gba  # noqa: E402  (songs: music/Furnace, converted: music/Furnace/converted)
import gg_stream  # noqa: E402  (stream packing and C output)

CLOCK = 3579545
LOWEST = CLOCK / 32 / 1023
# Noise bass: a voice is bass below BASS_MAX (G3: what the ear calls bass, not the squares' lowest
# note 109 Hz, so a bass line around A2 no longer flips between noise and square); the voice that
# was the bass stays it up to BASS_MAX * BASS_KEEP (no flipping around the limit either)
BASS_MAX = 196.0
BASS_KEEP = 1.26          # 4 semitones
FRAME_RATE = CLOCK / (228 * 262)
NOISE_PRESETS = [CLOCK / 16 / n / 2 for n in (16, 32, 64)]   # LFSR shift rates of modes 0..2


def att_of(amp):
    """Linear amplitude (1.0 = full) -> PSG attenuation step (2 dB each, 15 = off)"""
    if amp <= 0.02:
        return 15
    return max(0, min(15, round(-20 * math.log10(min(amp, 1.0)) / 2)))


def period(hz):
    return max(1, min(1023, round(CLOCK / 32 / hz)))


def octave_up(hz):
    while hz < LOWEST:
        hz *= 2
    return hz


DUTY_AMP = {0: math.sqrt(.125 * .875) / .5, 1: math.sqrt(.25 * .75) / .5, 2: 1.0, 3: math.sqrt(.25 * .75) / .5}
NOISE_BASS_GAIN = .5 / math.sqrt(1 / 16 * 15 / 16)     # 1/16 pulse vs square, ~6 dB


FURNACE = Path(os.environ.get("FUR2GB_FURNACE") or
               Path(os.environ["FUR2GB_DIR"]) / ".build" / "furnace-0682-build" / "furnace.exe")
RENDERS = REPO / ".cache" / "gg_furnace_renders"   # Furnace's per-channel WAVs, per song hash


def furnace_levels(fur, hz, n):
    """How loud each GB channel really is, tick by tick: peak-to-peak of Furnace's own per-channel
    render, in 4-bit DAC levels (0..15). Furnace's GB core plays zombie-mode volume tricks and
    envelopes exactly, which a hand-written APU model gets wrong; pitches still come from the model."""
    import hashlib
    import subprocess
    import wave
    import numpy as np
    # one loop: the GB song's ticks run on through the loop once more (the stream jumps back to
    # its loop point there); a render without it (-loops 0) left that part silent
    key = hashlib.sha256(fur.read_bytes()).hexdigest()[:16] + "_l1"
    RENDERS.mkdir(parents=True, exist_ok=True)
    base = RENDERS / key
    if not (RENDERS / f"{key}_c04.wav").exists():
        subprocess.run([str(FURNACE), "-loops", "1", "-outmode", "perchan", "-output",
                        str(base) + ".wav", str(fur)], capture_output=True, timeout=600)
    lv = np.zeros((n, 4))
    for ch in range(4):
        w = wave.open(str(RENDERS / f"{key}_c0{ch + 1}.wav"))
        sr, nc = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float).reshape(-1, nc)
        spt = sr / hz
        win = int(max(spt, sr * (0.032 if ch == 2 else 0.016)))
        for t in range(n):
            a = int(t * spt)
            seg = x[a:a + win]
            if len(seg):
                lv[t, ch] = (seg.max(0) - seg.min(0)).max()
    return lv


def calibrate(levels, triggers):
    """p2p units per DAC level, from pulse/noise ticks right after a trigger (volume = NRx2 >> 4)"""
    import numpy as np
    r = [levels[t, ch] / v for t, ch, v in triggers if v >= 8 and levels[t, ch] > 0]
    return float(np.median(r)) if r else 1.0


def wave_shape(r):
    """(peak-to-peak in levels, RMS/half-pp) of the wave RAM: how a wave compares with a square"""
    s = []
    for b in r[0x30:0x40]:
        s += [b >> 4, b & 15]
    pp = max(s) - min(s)
    mean = sum(s) / 32
    rms = math.sqrt(sum((x - mean) ** 2 for x in s) / 32)
    return pp, (rms / (pp / 2) if pp else 0.0)


_wave_cache = {}
WAVE_SHARE = 0.9      # --wave-share
LAYER = True          # --no-layer turns it off
DOUBLE = True         # --no-double: noise bass not doubled on a free square
LAYER_SHARE = 0.20    # even-harmonic energy share for an octave layer (--layer-share; a sawtooth has 0.25)
SAME_NOTE = math.log(2) / 24   # a clone within a quarter tone of a note already playing is left out


def wave_info(r):
    """(m, odd, even) for the wave RAM. m: how many times the register frequency it is heard at -
    the largest m whose harmonic multiples carry >= WAVE_SHARE of the energy (2 / 4 when the 32
    samples hold several cycles), else 1. odd / even: amplitude shares (sqrt of energy) of the odd
    and even harmonics, for a mixed wave played as a square plus a quieter square an octave up."""
    key = bytes(r[0x30:0x40])
    if key not in _wave_cache:
        s = [v for b in key for v in (b >> 4, b & 15)]
        mean = sum(s) / 32
        e = []
        for k in range(1, 17):
            re = sum((x - mean) * math.cos(2 * math.pi * k * i / 32) for i, x in enumerate(s))
            im = sum((x - mean) * math.sin(2 * math.pi * k * i / 32) for i, x in enumerate(s))
            e.append(re * re + im * im)
        tot = sum(e) or 1.0
        m = 1
        for cand in (8, 6, 4, 3, 2):
            if sum(e[k - 1] for k in range(cand, 17, cand)) >= WAVE_SHARE * tot:
                m = cand
                break
        even = sum(e[1::2]) / tot if m == 1 else 0.0
        _wave_cache[key] = (m, math.sqrt(1 - even), math.sqrt(even))
    return _wave_cache[key]


def gb_voices(apu, lv):
    """[(ch, hz, amp, left, right, extra)] of what sounds; amp 0..1 = GG loudness (a full 50 % square
    is 1). lv: this tick's measured level per channel (DAC levels, 15 = full)."""
    out = []
    if not apu.r[0x26] & 0x80:
        return out
    pan = apu.r[0x25]
    for ch in range(4):
        if lv[ch] < 0.6:      # quieter than about half a DAC level: silent
            continue
        amp = min(lv[ch] / 15, 1.0)
        b = 0x10 + 5 * ch
        if ch < 2:
            hz = 131072 / (2048 - (apu.r[b + 3] | (apu.r[b + 4] & 7) << 8))
            extra = apu.r[b + 1] >> 6
            amp *= DUTY_AMP[extra]
        elif ch == 2:
            mult, odd, even = wave_info(apu.r)
            hz = 65536 / (2048 - (apu.r[0x1D] | (apu.r[0x1E] & 7) << 8)) * mult
            pp, shape = wave_shape(apu.r)
            amp *= shape
            # mixed wave: the octave layer's amplitude (played only if a square is free)
            extra = amp * even if LAYER and even * even >= LAYER_SHARE else None
            if extra is not None:
                amp *= odd
        else:
            hz, extra = None, apu.r
        out.append((ch, hz, amp, bool(pan >> (ch + 4) & 1), bool(pan >> ch & 1), extra))
    return out


class Mapper:
    def __init__(self, bass, attack):
        self.bass = bass
        self.attack = attack
        self.drum_age = 99      # ticks since the last noise trigger
        self.slot_of = {}       # GB channel -> square it had last tick (keeps voices in place)
        self.bass_ch = None     # GB channel that was the noise bass last tick

    def tick(self, voices, drum_trig):
        """GG state for this tick: tone[3], att[4], noise mode (or None), pan, retrigger"""
        if drum_trig:
            self.drum_age = 0
        else:
            self.drum_age += 1
        tonal = [v for v in voices if v[0] != 3]
        drum = next((v for v in voices if v[0] == 3), None)
        tone, att, pan = [None] * 3, [15] * 4, 0
        noise_mode, retrig = None, False

        low = sorted([v for v in tonal
                      if v[1] < BASS_MAX * (BASS_KEEP if v[0] == self.bass_ch else 1.0)], key=lambda v: v[1])
        bass = low[0] if self.bass == "noise" and low else None
        self.bass_ch = bass[0] if bass else None
        drum_owns = drum is not None and (bass is None or self.drum_age < self.attack)
        squares = [v for v in tonal if v is not bass]
        # squares 0/1 first, square 2 (needed by noise bass / exact drum rate) last
        free = [0, 1] + ([2] if bass is None else [])
        assign = {}
        # no room for every voice: the lowest ones are left out (a lead an octave up stays heard;
        # before, whoever had a square last tick kept it). Noise bass and drums are not squares.
        squares = sorted(squares, key=lambda v: -v[1])[:len(free)]
        for v in sorted(squares, key=lambda v: self.slot_of.get(v[0], 9)):
            s = self.slot_of.get(v[0])
            if s in free:
                assign[v[0]] = s
                free.remove(s)
        for v in squares:
            if v[0] not in assign and free:
                assign[v[0]] = free.pop(0)
        self.slot_of = dict(assign)
        # a mixed wave's octave layer on a square nothing else needs (square 3 is kept for the
        # noise bass's pitch); the wave itself may be on a square or be the noise bass
        if bass is None:
            free = [f for f in free if f != 2] + [f for f in free if f == 2]
        # noise bass doubled on a free square (lowest octave a square reaches): a much stronger
        # bass, and it keeps sounding while a drum hit has the noise channel
        # notes the real voices already play: a clone (bass doubling, octave layer) of one of
        # those is left out - the GB song may already double its bass itself (DryOut)
        playing = [octave_up(v[1]) for v in squares]

        def taken(hz):
            return any(abs(math.log(hz / p)) < SAME_NOTE for p in playing)

        doubled = False
        if bass is not None and DOUBLE and free:
            hz = octave_up(bass[1])
            if not taken(hz):
                s = free.pop(0)
                tone[s] = period(hz)
                att[s] = att_of(bass[2])
                pan |= (bass[3] << (4 + s)) | (bass[4] << s)
                playing.append(hz)
            doubled = True    # (or already played by another voice)
        for v in tonal:
            if v is bass and doubled:
                continue      # the doubling already plays its octave
            if v[0] == 2 and v[5] is not None and free:
                hz = octave_up(v[1] * 2)
                if taken(hz):
                    continue
                s = free.pop(0)
                tone[s] = period(hz)
                att[s] = att_of(v[5])
                pan |= (v[3] << (4 + s)) | (v[4] << s)
                playing.append(hz)
        for v in squares:
            s = assign.get(v[0])
            if s is None:
                continue      # can't happen with 3 GB tonal channels, kept for safety
            tone[s] = period(octave_up(v[1]))
            att[s] = att_of(v[2])
            pan |= (v[3] << (4 + s)) | (v[4] << s)

        if bass is not None and not drum_owns:
            tone[2] = period(bass[1] * 16)
            att[2] = 15
            att[3] = att_of(bass[2] * NOISE_BASS_GAIN)
            noise_mode = 3          # periodic, rate from square 3
            pan |= (bass[3] << 7) | (bass[4] << 3)
        elif drum_owns:
            shift = drum_rate(drum)   # LFSR shift rate the GB uses
            # always the nearest fixed rate: square 3 for the exact rate is often busy (a third
            # voice), and a drum then changed its pitch from one bar to the next (user, 2026-11-23)
            noise_mode = 4 | min(range(3), key=lambda i: abs(math.log(NOISE_PRESETS[i] / shift)))
            att[3] = att_of(drum[2])
            retrig = drum_trig or self.drum_age == 0
            if bass is not None and not doubled and tone[2] is None:
                # the noise bass lost the noise channel to the drum: on square 3 meanwhile (free:
                # drums use the fixed rates), or the bass went silent at every hit (Jumper ch 1)
                tone[2] = period(octave_up(bass[1]))
                att[2] = att_of(bass[2])
                pan |= (bass[3] << 6) | (bass[4] << 2)
            pan |= (drum[3] << 7) | (drum[4] << 3)
        return tone, att, noise_mode, pan, retrig


class Stream:
    """Per-frame PSG writes (tools/gg_stream.py's format): only changes, noise register on (re)trigger"""

    def __init__(self):
        self.reset()
        self.chunks = []

    def reset(self):
        """Forget what the chip holds: the next frame writes everything (a loop's first frame)"""
        self.tone = [None] * 3
        self.att = [None] * 4
        self.noise = None
        self.pan = None

    def frame(self, tone, att, noise_mode, pan, retrig):
        out = []
        for s in range(3):
            if tone[s] is not None and tone[s] != self.tone[s]:
                out += [0x80 | s << 5 | tone[s] & 15, tone[s] >> 4 & 0x3F]
                self.tone[s] = tone[s]
        if noise_mode is not None and (noise_mode != self.noise or retrig):
            out.append(0xE0 | noise_mode)
            self.noise = noise_mode
        for c in range(4):
            if att[c] != self.att[c]:
                out.append(0x90 | c << 5 | att[c])
                self.att[c] = att[c]
        p = pan if pan != self.pan else None
        self.pan = pan
        self.chunks.append(bytes([len(out) | (0x80 if p is not None else 0)])
                           + (bytes([p]) if p is not None else b"") + bytes(out))


def convert(name, bass, attack, key_frame=None):
    """key_frame: a frame that writes every register (the loop start: the stream jumps back there)"""
    found = [(n, s) for n, s in gba.songs(name) if n.lower() == name.lower()] or list(gba.songs(name))
    if not found:
        sys.exit(f"no converted song matching {name!r} in {gba.CACHE}")
    stem, song = found[0]
    hz, n = song["hz"], song["ticks"]
    levels = furnace_levels(gba.SRC / f"{stem}.fur", hz, n)

    def model():
        return gba.PlayerModel(song["chunks"], song["entries"], song["waves"], hz, song["anticlick"])

    # pass 1: calibrate the render's scale on trigger ticks (volume = NRx2's top nibble there)
    m, apu, trig = model(), gba.APU(), []
    for t in range(n):
        w = m.tick()
        for a, v in w:
            apu.write(a, v)
        for ch in (0, 1, 3):
            b = 0x10 + 5 * ch
            writes = [a for a, v in w if a == b + 2]
            if any(a == b + 4 and v & 0x80 for a, v in w) and len(writes) <= 1:
                trig.append((t, ch, apu.r[b + 2] >> 4))
        apu.advance(1 / hz)
    levels /= calibrate(levels, trig)

    m, apu = model(), gba.APU()
    mapper = Mapper(bass, attack)
    st = Stream()
    tick, pending_trig, state = 0, False, None
    frames = int(n / hz * FRAME_RATE)
    for f in range(frames):
        want = int((f + 1) * hz / FRAME_RATE)   # ticks due by the end of this frame
        while tick < min(want, n):
            trig = False
            for a, v in m.tick():
                if a == 0x23 and v & 0x80:
                    trig = True
                apu.write(a, v)
            state = mapper.tick(gb_voices(apu, levels[tick]), trig)
            pending_trig |= state[4]
            apu.advance(1 / hz)
            tick += 1
        if f == key_frame:
            st.reset()
        if state:
            st.frame(*state[:4], pending_trig)
            pending_trig = False
    return stem, song, st.chunks


def drum_rate(v):
    """LFSR shift rate of the GB noise voice v (its 6th field is the APU's registers)"""
    nr43 = v[5][0x22]
    return 524288 / ((nr43 & 7) or 0.5) / 2 ** ((nr43 >> 4) + 1)


def render_wav(chunks, path, rate=44100):
    """Plays the stream through a simple SN76489 model (Sega 16-bit LFSR) into a stereo WAV"""
    import wave
    import numpy as np
    vol_tab = np.array([10 ** (-2 * i / 20) for i in range(15)] + [0.0])
    tone, att = [1, 1, 1], [15] * 4
    nmode, lfsr, latch, pan = 0, 0x8000, 0, 0xFF
    phase = [0.0] * 3          # in half periods
    nphase, nout = 0.0, 1
    step = CLOCK / 16 / rate   # PSG counter steps per output sample
    acc, L, R = 0.0, [], []
    for ch in chunks:
        h, p = ch[0], 1
        if h & 0x80:
            pan, p = ch[1], 2
        for b in ch[p:p + (h & 0x7F)]:
            if b & 0x80:
                latch = b >> 5 & 3
                if b & 0x10:
                    att[latch] = b & 15
                elif latch == 3:
                    nmode, lfsr = b & 7, 0x8000
                else:
                    tone[latch] = tone[latch] & 0x3F0 | b & 15
            else:
                tone[latch] = (b & 0x3F) << 4 | tone[latch] & 15
        acc += rate / FRAME_RATE
        k = int(acc)
        acc -= k
        t = np.arange(1, k + 1)
        l = np.zeros(k)
        r = np.zeros(k)
        for c in range(3):
            ph = phase[c] + t * step / max(tone[c], 1)
            phase[c] = ph[-1] % 2
            a = vol_tab[att[c]] * (tone[c] > 1) * np.where(np.floor(ph) % 2 < 1, 1.0, -1.0)
            l += a * (pan >> (4 + c) & 1)
            r += a * (pan >> c & 1)
        n_per = max((0x10, 0x20, 0x40, tone[2])[nmode & 3], 1)
        ph = nphase + t * step / n_per          # half periods of the noise counter
        edges = np.floor(ph).astype(np.int64) - int(np.floor(nphase))
        nphase = ph[-1]
        total = int(edges[-1])
        outs = np.empty(total + 1)
        outs[0] = lfsr & 1
        for e in range(1, total + 1):
            nout = -nout
            if nout > 0:      # LFSR shifts on the counter output's rising edge
                fb = ((lfsr & 1) ^ (lfsr >> 3 & 1)) if nmode & 4 else (lfsr & 1)
                lfsr = (lfsr >> 1) | (fb << 15)
            outs[e] = lfsr & 1
        a = vol_tab[att[3]] * (outs[edges] * 2 - 1)
        l += a * (pan >> 7 & 1)
        r += a * (pan >> 3 & 1)
        L.append(l)
        R.append(r)
    pcm = np.stack([np.concatenate(L), np.concatenate(R)], 1) / 6   # about as loud as Furnace's GB render
    pcm -= pcm.mean(0)
    data = (np.clip(pcm, -1, 1) * 30000).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data)


def main():
    global WAVE_SHARE, LAYER, DOUBLE, LAYER_SHARE
    ap = argparse.ArgumentParser()
    ap.add_argument("song")
    ap.add_argument("--bass", choices=("noise", "octave"), default="noise")
    ap.add_argument("--attack", type=int, default=3, help="ticks a drum hit keeps the noise channel")
    ap.add_argument("--wave-share", type=float, default=WAVE_SHARE,
                    help="energy share in harmonic multiples of m for a wave to play m times higher")
    ap.add_argument("--no-layer", action="store_true", help="no octave layer for mixed waves")
    ap.add_argument("--layer-share", type=float, default=LAYER_SHARE,
                    help="even-harmonic energy share from which a wave gets an octave layer")
    ap.add_argument("--no-double", action="store_true", help="don't double noise bass on a free square")
    ap.add_argument("--wav", type=Path)
    ap.add_argument("--no-c", action="store_true", help="don't write the C files")
    ap.add_argument("--out", default=gg_stream.OUT, help="where the C files go (default temp_gg/music)")
    a = ap.parse_args()
    WAVE_SHARE, LAYER, DOUBLE, LAYER_SHARE = a.wave_share, not a.no_layer, not a.no_double, a.layer_share
    stem, song, chunks = convert(a.song, a.bass, a.attack)
    size = sum(map(len, chunks))
    print(f"{stem}: {len(chunks)} frames ({len(chunks) / FRAME_RATE:.0f} s), {size} bytes, "
          f"bass={a.bass} attack={a.attack}")
    if not a.no_c:
        gg_stream.write_c(chunks, a.out)
    if a.wav:
        render_wav(chunks, a.wav)
        print(f"wrote {a.wav}")


if __name__ == "__main__":
    main()
