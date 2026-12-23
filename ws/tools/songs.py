#!/usr/bin/env python3
"""The game's songs for the WonderSwan: ws/gen/song_<name>.bin and songs.json (ws/tools/convert.py puts them in the ROM).

Furnace writes down what each Game Boy song does to the Game Boy's sound chip (VGM). A model of that chip (envelopes, volume
tricks, lengths, sweep) says what its 4 channels play at each frame of ours, and that is what the WonderSwan's 4 channels are set to:
  squares  channels 1, 2: the duty as a waveform. High notes with 2 or 4 waves in the 32 samples: finer pitch
  wave     channel 3: the same 32 samples of 4 bits
  noise    channel 4: the console's shift register at the Game Boy's rate
Per frame: n, then n pairs (what, value). what: 0x80-0x91 the port; 0xC0 + channel + 4 h: waveform number value + 256 h. n = 255: back to the
loop, 254: the end, 253: on at the next bank's start. In front: the loop's place (4 bytes), the number of waveforms (2), then these,
16 bytes each.
Usage: python ws/tools/songs.py [song ...]"""
import json
import re
import struct
import subprocess
import sys
import tempfile
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "ws" / "gen"
FURNACE = ROOT.parent / "fur2gb" / ".build" / "furnace-0682-build" / "furnace.exe"
FPS = 12000 / 201
CLOCK = 3072000
DUTY = {0: 1, 1: 2, 2: 4, 3: 6}                     # high eighths


def ident(name):
    i = re.sub(r"[^a-z0-9]", "", name.lower())
    return "s" + i if i[0].isdigit() else i


def vgm_writes(fur):
    """[(time in s, register from 0xFF10 on, value)], length, loop start (s, None)"""
    with tempfile.TemporaryDirectory() as tmp:
        v = Path(tmp) / "s.vgm"
        subprocess.run([str(FURNACE), "-loops", "0", "-vgmout", str(v), str(fur)], capture_output=True, timeout=300)
        d = v.read_bytes()
    if d[:2] == b"\x1f\x8b":
        import gzip
        d = gzip.decompress(d)
    total, lo, ln = struct.unpack_from("<3I", d, 0x18)
    p, t, out = 0x34 + struct.unpack_from("<I", d, 0x34)[0], 0, []
    while p < len(d):
        c = d[p]
        if c == 0xB3:
            out.append((t / 44100, d[p + 1], d[p + 2]))
            p += 3
        elif c == 0x61:
            t += struct.unpack_from("<H", d, p + 1)[0]
            p += 3
        elif c == 0x62:
            t += 735
            p += 1
        elif c == 0x63:
            t += 882
            p += 1
        elif 0x70 <= c <= 0x7F:
            t += (c & 15) + 1
            p += 1
        elif c == 0x67:
            p += 7 + struct.unpack_from("<I", d, p + 3)[0]
        elif c == 0x66:
            break
        else:
            raise SystemExit("%s: VGM command %02x" % (fur, c))
    return out, total / 44100, (total - ln) / 44100 if lo else None


class Chip:
    """the Game Boy's sound chip as far as one hears it at a frame's end"""
    def __init__(self):
        self.r = [0] * 0x30
        self.vol = [0] * 4
        self.on = [False] * 4
        self.env = [0] * 4                         # steps to the next envelope change
        self.len = [0] * 4
        self.shadow, self.sweep = 0, 0
        self.seq = 0
        self.kick = False
        self.hit = [0] * 4                         # the volume a note started with in this frame

    def dac(self, c):
        return bool(self.r[0x0A] & 0x80) if c == 2 else bool(self.r[c * 5 + 2] & 0xF8)

    def freq(self, c):
        return self.r[c * 5 + 3] | (self.r[c * 5 + 4] & 7) << 8

    def write(self, a, v):
        old, self.r[a] = self.r[a], v
        c, k = a // 5, a % 5
        if a >= 0x14:
            return
        if k == 1:
            self.len[c] = (256 if c == 2 else 64) - (v if c == 2 else v & 63)
        if k == 2 and c != 2:
            if not v & 0xF8:
                self.on[c] = False
            elif self.on[c]:                        # the volume changed while it sounds
                x, up = self.vol[c], bool(v & 8)
                tick = v & 7 and not old & 7 or v & 15 == 8 and old & 15 == 8
                if (old ^ v) & 8:
                    if up:
                        x = x ^ 15 if not old & 7 else 14 - x
                        tick = False
                    else:
                        x = 16 - x
                if tick:
                    x += 1 if up else -1
                self.vol[c] = x & 15
        if k == 0 and c == 2 and not v & 0x80:
            self.on[2] = False
        if k == 4 and v & 0x80:
            self.on[c] = self.dac(c)
            if not self.len[c]:
                self.len[c] = 256 if c == 2 else 64
            if c != 2:
                self.vol[c] = self.r[c * 5 + 2] >> 4
                self.env[c] = (self.r[c * 5 + 2] & 7) or 8
            self.hit[c] = self.vol[c] if self.on[c] else 0
            if c == 3:
                self.kick = True
            if c == 0:
                self.shadow = self.freq(0)
                self.sweep = (self.r[0] >> 4 & 7) or 8

    def clock(self):
        """1 / 512 s"""
        s = self.seq = self.seq + 1 & 7
        if not s & 1:
            for c in range(4):
                if self.r[c * 5 + 4] & 0x40 and self.len[c]:
                    self.len[c] -= 1
                    if not self.len[c]:
                        self.on[c] = False
        if s in (2, 6) and self.on[0] and self.r[0] & 0x70:
            self.sweep -= 1
            if self.sweep <= 0:
                self.sweep = self.r[0] >> 4 & 7
                if self.r[0] & 7:
                    d = self.shadow >> (self.r[0] & 7)
                    f = self.shadow - d if self.r[0] & 8 else self.shadow + d
                    if f > 2047:
                        self.on[0] = False
                    else:
                        self.shadow = f
                        self.r[3], self.r[4] = f & 255, self.r[4] & 0xF8 | f >> 8
        if s == 7:
            for c in (0, 1, 3):
                n = self.r[c * 5 + 2]
                if self.on[c] and n & 7:
                    self.env[c] -= 1
                    if self.env[c] <= 0:
                        self.env[c] = n & 7
                        self.vol[c] = min(15, self.vol[c] + 1) if n & 8 else max(0, self.vol[c] - 1)


def wave_bytes(s):
    return bytes(s[i] | s[i + 1] << 4 for i in range(0, 32, 2))


def state(chip, waves):
    """{what: value} of the console for what the chip plays now"""
    out = {}
    pan, master = chip.r[0x15], chip.r[0x14]
    ml, mr = (master >> 4 & 7) + 1, (master & 7) + 1

    def wave(c, s):
        out[0xC0 + c] = waves.setdefault(wave_bytes(s), len(waves))

    def volume(c, v):
        a = [min(15, round(v * m / 8)) if v and pan >> (c + s) & 1 else 0 for m, s in ((ml, 4), (mr, 0))]
        out[0x88 + c] = a[0] << 4 | a[1]
        return any(a)

    def pitch(c, rate):
        d = 2048 - max(1, min(2048, round(CLOCK / rate)))
        out[0x80 + 2 * c], out[0x81 + 2 * c] = d & 255, d >> 8
    for c in (0, 1):
        if not volume(c, chip.vol[c] if chip.on[c] else chip.hit[c]):
            continue
        hz = 131072 / (2048 - chip.freq(c))
        n = 4 if hz >= 220 else 2 if hz >= 110 else 1       # waves in the 32 samples
        if CLOCK / (hz * 32 / n) > 2048:
            n = 1
        up = DUTY[chip.r[c * 5 + 1] >> 6] * 4 // n
        wave(c, ([15] * up + [0] * (32 // n - up)) * n)
        pitch(c, hz * 32 / n)
    lv = chip.r[0x0C] >> 5 & 3
    s = [v for b in chip.r[0x20:0x30] for v in (b >> 4, b & 15)]
    if chip.on[2] and lv:
        s = [v >> (lv - 1) for v in s]
        if volume(2, 15 if len(set(s)) > 1 else 0):
            wave(2, s)
            pitch(2, 2097152 / (2048 - chip.freq(2)))
    else:
        volume(2, 0)
    if volume(3, chip.vol[3] if chip.on[3] else chip.hit[3]):
        n = chip.r[0x12]
        rate = 524288 / ((n & 7) or .5) / 2 ** ((n >> 4) + 1)
        if n & 8:                                   # the short one: 127 steps, here 254 at twice the rate
            out[0x8E] = 0x10 | 2
            rate *= 2
        else:
            out[0x8E] = 0x10
        if chip.kick:
            out[0x8E] |= 8
        pitch(3, rate)
    chip.kick = False
    chip.hit = [0] * 4                             # (a hit shorter than a frame: a frame of it)
    return out


def convert(name, fur, end_ticks):
    import hashlib
    key = hashlib.sha256(fur.read_bytes() + Path(__file__).read_bytes() + b"%d" % end_ticks).hexdigest()
    note, bin_ = OUT / ("song_%s.txt" % name), OUT / ("song_%s.bin" % name)
    if note.exists() and bin_.exists() and note.read_text().startswith(key):
        return name + ": as before", int(note.read_text().split()[1])
    hz = struct.unpack_from("<f", zlib.decompress(fur.read_bytes()), 44)[0]
    writes, total, loop = vgm_writes(fur)
    if end_ticks:                                   # up to where the Game Boy stops it
        total, loop = end_ticks / hz, None
    frames = int(total * FPS)
    lf = None if loop is None else min(frames - 1, round(loop * FPS))
    chip, waves, k, clk = Chip(), {}, 0, 0
    last, body, loop_at = {}, [], None            # body: one piece a frame
    for f in range(frames):
        t = (f + 1) / FPS
        while True:
            tw = writes[k][0] if k < len(writes) else 1e9
            tc = (clk + 1) / 512
            if min(tw, tc) >= t:
                break
            if tw <= tc:
                chip.write(writes[k][1], writes[k][2])
                k += 1
            else:
                chip.clock()
                clk += 1
        now = state(chip, waves)
        if f == lf:                                 # (whatever the end left)
            loop_at, last = len(body), {}
        new = [(a, v) for a, v in now.items() if last.get(a) != v or a == 0x8E and v & 8]
        last.update(now)
        new.sort(key=lambda p: (p[0] & 0xF8) != 0x88)       # (quiet first, then what it plays)
        body.append(bytes([len(new)]) + b"".join(bytes((a | v >> 8 << 2, v & 255) if a >= 0xC0 else (a, v)) for a, v in new))
    body.append(b"\xfe" if loop_at is None else b"\xff")
    assert len(waves) <= 4096, len(waves)
    d, at = bytearray(struct.pack("<HHH", 0, 0, len(waves)) + b"".join(waves)), 0
    head = len(d)
    for i, b in enumerate(body):
        if len(d) % 65536 + len(b) + 1 > 65535:     # on in the next bank
            d.append(253)
            d += bytes(-len(d) % 65536)
        if i == loop_at:
            at = len(d)
        d += b
    struct.pack_into("<I", d, 0, at)
    bin_.write_bytes(d)
    note.write_text("%s %d" % (key, head))
    return "%s: %.1f ticks/s, %d frames, loop %s, %d waveforms, %d KB" % (name, hz, frames, lf, len(waves), len(d) >> 10), head


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    text = (ROOT / "include" / "furnace_songs.h").read_text()
    ids = {int(v): n.lower() for n, v in re.findall(r"#define FUR_([A-Z0-9_]+) (\d+)\n", text) if n not in ("NUM_SONGS", "CODE_BANK")}
    ends = [int(x) for x in re.search(r"#define FUR_SONG_ENDS \{ (.*?) \}", text).group(1).split(",")]
    furs = {ident(f.stem): f for f in (ROOT / "music" / "Furnace").glob("*.fur")}
    names = sys.argv[1:] or [ids[i] for i in range(len(ends))]
    at = json.loads((OUT / "songs.json").read_text()) if sys.argv[1:] and (OUT / "songs.json").exists() else {}
    end = {n: ends[i] for i, n in ids.items() if i < len(ends)}
    with ProcessPoolExecutor(5) as ex:
        for n, (text, head) in zip(names, ex.map(convert, names, [furs[n] for n in names], [end[n] for n in names])):
            print(text)
            d = (OUT / ("song_%s.bin" % n)).read_bytes()
            at[n] = [head, *reversed(divmod(struct.unpack_from("<I", d)[0], 65536))]
    (OUT / "songs.json").write_text(json.dumps(at))


if __name__ == "__main__":
    main()
