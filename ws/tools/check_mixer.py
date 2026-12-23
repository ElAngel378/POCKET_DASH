#!/usr/bin/env python3
"""The game's music in Mesen, sample by sample, against what the song should give. python ws/tools/check_mixer.py [seconds]   (first level)"""
import sys

import numpy as np

import music
import xm
from convert import level_song
from play_ws import run

LUA = '''local last = 0
every = function() set($debug_mode, 1)
  local n = w($mus_frame)
  if n > 1 and n ~= last and r($mus_on) == 1 then
    if last > 0 and n ~= last + 1 then print("J " .. last .. " " .. n) end
    last = n
    n = n - 1 -- (this one's interrupt may still be at work: the one before)
    local a, b = $mus_pcm, 200 if n %% 2 == 1 then a, b = $mus_pcm + 200, 202 end
    local t = {} for i = 0, b - 1 do t[#t + 1] = string.format("%%02x", r(a + i)) end
    print("F " .. n .. " " .. table.concat(t)) end end'''.replace("%%", "%")


def main():
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 80
    out = run(int(secs * 60), LUA, raw=True)
    fr = [x.split() for x in out if x.startswith("F ")]
    got = np.concatenate([np.frombuffer(bytes.fromhex(x[2]), np.int8) for x in fr]).astype(int)
    name = (sys.argv[2:] or ["stereomadness"])[0]
    s = music.song(level_song(name))
    a = object.__new__(xm.Song)
    a.nc, a.ticks = 8, [(n, [(st, q, v * 64) for st, q, v in row]) for n, row in s["ticks"]]
    a.smp = [(np.frombuffer(y, np.int8), e, l) for y, e, l in s["samples"]]
    late = music.TEMPO.get(music.MODULES[level_song(name)], (1, 0))[1]
    # the start leaves samples out of the first ticks: compared from half a second on
    want = np.floor(a.voices(secs + 2).sum(0) + 64 + .001).astype(int) >> 7
    skip = music.DELAY + int(late * 12)
    at, n = 6000, min(len(got), len(want) - max(0, skip)) - 6000
    best = min((int((got[at:at + 4000] != want[at + skip + d:at + skip + d + 4000]).sum()), d) for d in range(-420, 421))
    d = best[1]
    first = sum(202 if k % 2 else 200 for k in range(1, int(fr[0][1])))
    e = got[at:at + n] - want[at + skip + d:at + skip + d + n]
    print("%d frames from %s, jumps %s; %d samples, %d not as they should be (off by %d at most), moved by %d (0: right on time); loudest %d, effective %.0f" % (
        len(fr), fr[0][1], [x for x in out if x.startswith("J ")][:3], n, (e != 0).sum(), abs(e).max(), d - first, abs(got).max(), got.std()))


if __name__ == "__main__":
    main()
