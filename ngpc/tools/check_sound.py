#!/usr/bin/env python3
"""A level's song in the emulator: the sound chip's state after every frame against the song's own data, and what is heard as
ngpc/build/song_<level>.wav. Usage: python ngpc/tools/check_sound.py [level] [seconds]"""
import struct
import sys
import wave

import music_ngpc as music
from compare import level_names
from emu import NG, Emu, native

name = sys.argv[1] if len(sys.argv) > 1 else "stereomadness"
secs = int(sys.argv[2]) if len(sys.argv) > 2 else 20
row = next(l for l in (NG / "gen" / "levels.c").read_text().splitlines() if l.endswith("// " + name))
d, _, _ = list(music.songs().values())[int(row.split("{")[1].split(",")[5])]
# what the chip should hold after each frame
p, want, latch, reg = 0, [], [0, 0], [[0] * 8, [0] * 8]
while d[p] < 0xFE and len(want) < secs * 60:
    n, p = d[p], p + 1
    for _ in range(n):
        for s in (0, 1):
            v = d[p + s]
            if v & 0x80:
                latch[s] = v >> 4 & 7
                r = latch[s]
                reg[s][r] = v & 15 if r & 1 or r == 6 else reg[s][r] & 0x3F0 | v & 15
            else:
                r = latch[s]
                reg[s][r] = reg[s][r] & 15 | (v & 63) << 4 if not r & 1 and r != 6 else v & 15
        p += 2
    want.append((tuple(reg[0][:6:2]), tuple(reg[0][1::2]), tuple(reg[1][1::2]), reg[1][4]))
e = Emu().enter(name)
got, pcm = {}, b""
for f in range(secs * 60 + 90):
    e.set("debug_mode", 1)
    e.run()
    pcm += e.m.audio()
    if e.r("mus_on"):
        got[e.w("mus_frame")] = (e.m.apu_state(), e.w("cam_px"))
if f == 0 or not got:
    sys.exit("no music")
with wave.open(str(NG / "build" / ("song_%s.wav" % name)), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100); w.writeframes(pcm)
x = struct.unpack("<%dh" % (len(pcm) // 2), pcm)
print("%.1f s, loudest %d" % (len(x) / 88200, max(map(abs, x))))
k = min(got)
print("first frame seen:", k, "camera", got[k][1])
bad = seen = 0
for k, (a, _) in sorted(got.items()):
    if 2 <= k <= len(want):
        seen += 1
        # (a frame's bytes may just be on their way: each register as this frame's or the one's before. Periods in the chip's clocks: 16 a
        # step; a volume of 15: silent)
        A, B = want[k - 1], want[k - 2]
        chip = [*(v / 16 for v in a.square_period), a.noise_period_extra / 16, *(v > 0 for v in (*a.square_vol_left, a.noise_vol_left,
                *a.square_vol_right, a.noise_vol_right))]
        flat = lambda w: [*w[0], w[3], *(v < 15 for v in w[1] + w[2])]
        A, B = flat(A), flat(B)
        # (a silent channel's period does not matter: it may be the menu music's)
        bad += not all(c in (x, y) or i < 4 and not (chip[4 + i] or chip[8 + i]) for i, (c, x, y) in enumerate(zip(chip, A, B)))
print("%d frames compared with the song's data, %d different" % (seen, bad))
