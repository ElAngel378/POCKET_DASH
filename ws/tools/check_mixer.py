#!/usr/bin/env python3
"""The game's music in Mesen through a whole level: every sample in the console's ring against what the song should give, and that
none is written where the sound is just playing. python ws/tools/check_mixer.py [levels, or all; else the first] """
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import music
import xm
from convert import level_song
from play_ws import level_lua, level_names, run

LUA = '''local last, closest, far, nmin, nmax = 0, 999, 0, 999, 0
emu.addMemoryCallback(function()
  local n = w($mus_frame)
  if n > 0 and n ~= last and r($mus_on) == 1 and r($end_st) == 0 then
    if last > 0 and n ~= last + 1 then print("J " .. last .. " " .. n) end
    last = n
    local c, wp, t = r($mus_n), w($mus_wp), {}
    if c < nmin then nmin = c end if c > nmax then nmax = c end
    for i = c, 1, -1 do t[#t + 1] = string.format("%02x", r($mus_pcm + (wp - i) % 512)) end
    print("F " .. n .. " " .. table.concat(t)) end end, emu.callbackType.exec, $mus_tick, $mus_tick, cpu, emu.memType.wsMemory)
emu.addMemoryCallback(function() if w($mus_frame) < 2 then return end
  local s = emu.getState() local d = (w($mus_wp) - (512 - s["dmaController.sdmaLength"])) % 512
  if d < closest then closest = d end if d > far then far = d end end, emu.callbackType.exec, $out8, $out8, cpu, emu.memType.wsMemory)
every = function() set($debug_mode, 1) local x = w($cam_px) press({a = x % 150 < 40 or x % 370 < 9})
  if r($end_st) > 0 then print("M " .. closest .. " " .. far .. " " .. nmin .. " " .. nmax) emu.stop(0) end end'''


def one(name):
    out = run(6500, level_lua(level_names().index(name)) + LUA, raw=True)
    fr = [x.split() for x in out if x.startswith("F ")]
    got = [np.frombuffer(bytes.fromhex(x[2]), np.uint8).astype(int) - 128 for x in fr]
    s = music.song(level_song(name))
    ticks, at = s["ticks"], 0
    # the song as music.c plays it: the start skipped, ticks a sample shorter or longer to stay with the frames
    late = music.TEMPO.get(music.MODULES[level_song(name)], (1, 0))[1]
    skip = music.DELAY + int(late * 12)
    lens = []
    while skip < 0:
        lens.append(min(250, max(2, -skip)))
        skip += lens[-1]
    waits = len(lens)
    for n, _ in ticks:
        d = min(n - 2, max(0, skip))
        skip -= d
        lens.append(n - d)
    real, owed, left, k = [], 0, 0, 0
    for x in fr:
        n = int(len(x[2]) / 2)
        owed += 201 - n
        a = 0
        while a < n and k <= len(lens):
            if not left:
                if k == len(lens):
                    break
                left = lens[k]
                if 8 < left < 248 and owed:
                    e = 1 if owed > 0 else -1
                    left -= e
                    owed -= e
                real.append(left)
                k += 1
            m = min(left, n - a)
            a += m
            left -= m
    a = object.__new__(xm.Song)
    a.nc = 8
    a.ticks = [(n, []) for n in real[:waits]] + [(n, [(st, q, v * 64) for st, q, v in row]) for n, (_, row) in zip(real[waits:], ticks)]
    a.ticks = [(n, row or [(None, 0, 0)] * 8) for n, row in a.ticks]
    a.smp = [(np.frombuffer(y, np.int8), e, l) for y, e, l in s["samples"]]
    want = np.floor(a.voices().sum(0) + 64 + .001).astype(int) >> 7
    held = (abs(want + .5) > 128).sum()
    want = np.clip(want, -128, 127)
    got = np.concatenate(got)
    n = min(len(got), len(want))
    e = got[:n] - want[:n]
    m = [x.split()[1:] for x in out if x.startswith("M ")]
    m = list(map(int, m[0])) if m else [-1] * 4
    bad = " <-- BAD" if m[0] < 10 or m[1] > 500 or abs(e).max() > 8 else ""
    return "%-20s %d frames, jumps %s; %d samples, %d not as they should be (off by %d at most), %d held at the loudest; written %d to %d ahead of what plays; %d to %d a frame; song %+.1f ms off at the end%s" % (
        name, len(fr), [x for x in out if x.startswith("J ")][:3], n, (e != 0).sum(), abs(e).max(), held, *m, owed / 12, bad)


def main():
    with ThreadPoolExecutor(5) as ex:
        for t in ex.map(one, (level_names() if sys.argv[1:] == ["all"] else sys.argv[1:]) or level_names()[:1]):
            print(t, flush=True)


if __name__ == "__main__":
    main()
