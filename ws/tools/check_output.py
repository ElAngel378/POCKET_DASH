#!/usr/bin/env python3
"""What Mesen plays on the headphones: the console's output values read while it runs, through Mesen's own sum (WsApu.cpp: the value times an
unsigned volume, so a negative one would become the loudest positive one). python ws/tools/check_output.py [level] [seconds] [file.wav]"""
import sys
import wave

import numpy as np

import music
from convert import level_song
from play_ws import level_lua, level_names, run

LUA = '''local on = false
emu.addEventCallback(function() if w($mus_frame) > 2 then on = true end if on then local s = emu.getState() print("O " .. s["apu.voice.leftSample"] .. " " .. s["apu.voice.leftOutput"] .. " " .. tostring(s["apu.voice.enabled"])) end end, emu.eventType.endFrame)
every = function() set($debug_mode, 1) end'''


def mesen(v):
    p = (v.astype(np.int64) * 100) % 2**32 // 100       # int16 x uint32
    p = np.where(p >= 2**31, p - 2**32, p)
    return np.clip(p, -32768, 32767)


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "stereomadness"
    secs = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    out = [x.split() for x in run(int(secs * 60), level_lua(level_names().index(name)) + LUA, raw=True) if x.startswith("O ")]
    v = np.array([int(x[2]) for x in out[5:]])
    bad = (mesen(v) != v).sum()
    print("%d values read, %d..%d, middle %.0f; %d of them Mesen would play wrong" % (len(v), v.min(), v.max(), v.mean(), bad))
    s = music.song(level_song(name))
    if len(sys.argv) > 3:                               # the same samples as the console's buffer (check_mixer.py)
        import xm
        a = object.__new__(xm.Song)
        a.nc, a.ticks, a.loop = 8, [(n, [(st, q, w * 64) for st, q, w in row]) for n, row in s["ticks"]], None
        a.smp = [(np.frombuffer(y, np.int8), e, l) for y, e, l in s["samples"]]
        b = np.floor(a.voices(secs).sum(0) + 64 + .001).astype(int) >> 7
        w = mesen((b + 128) * 128) - 16384
        with wave.open(sys.argv[3], "wb") as f:
            f.setnchannels(1), f.setsampwidth(2), f.setframerate(12000)
            f.writeframes(w.astype("<i2").tobytes())
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
