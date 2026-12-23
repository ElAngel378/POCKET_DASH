#!/usr/bin/env python3
"""Runs MIXTEST.wsc in Mesen: is the sound in the console's memory what the song should give, sample by sample? How long does it take?
python ws/mixer/test.py [seconds [song ...]]"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build as B
import play_ws as P
import xm

BUILD = B.BUILD / "mixer"
LUA = '''
local last, pos, pn = 0, {}, 0
emu.addMemoryCallback(function() local s = emu.getState() if s["apu.ch1.enabled"] then local k = s["apu.ch1.samplePosition"] .. ":" .. s["apu.ch1.timer"] // 16
  pos[k] = (pos[k] or 0) + 1 end end, emu.callbackType.exec, $hbl, $hbl, cpu, emu.memType.wsMemory)
every = function()
  if f == 6 then set($mode, MODE) set($song_no, SONG) end
  press({right = f >= 8 and f < 11})
  local n = w($frames_n)
  if f > 11 and n ~= last and r($mode) == MODE then last = n
    local t = {}
    if MODE ~= 1 then local a, b = 0x2400, 200 if n % 2 == 1 then a, b = 0x2400 + 200, 202 end for i = 0, b - 1 do t[#t + 1] = string.format("%02x", r(a + i)) end end
    if MODE > 0 then local b = n % 2 == 1 and 202 or 200 local p = (w($wpos) - b) % 512
      for i = 0, b - 1, 2 do local q = (p + i) % 512 for c = 0, 3 do t[#t + 1] = string.format("%02x", r(0x2000 + (q // 32) * 64 + (q % 32) // 2 + c * 16)) end end end
    print("F " .. n .. " " .. r($load) .. " " .. w($late) .. " " .. table.concat(t)) end
  if f == LAST then for k, v in pairs(pos) do print("I " .. k .. " x" .. v) end end
end'''


def symbols():
    return {x.split()[2]: int(x.split()[0], 16) & 0xFFFFF for x in (BUILD / "mixtest.sym").read_text().splitlines() if len(x.split()) == 3}


def one(job):
    name, no, count, mode, secs = job
    import importlib.util
    sp = importlib.util.spec_from_file_location("mb", Path(__file__).with_name("mixtest.py"))
    mb = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(mb)
    P.symbols = symbols
    frames = int(secs * 60) + 12
    out = P.run(frames, LUA.replace("MODE", str(mode)).replace("SONG", str((no - 1) % count)).replace("LAST", str(frames - 1)), rom=B.WS / "bin" / "MIXTEST.wsc", raw=True)
    fr = [x.split() for x in out if x.startswith("F ")]
    _, _, _, _, mult, hw, order, _ = mb.one(name)
    s = xm.Song(B.WS / "music" / (name + ".xm"))
    stream = [[0] * 8, [j >> 1 for j in range(8)], [j & 1 for j in range(8)]][mode]
    ns = [1, 4, 2][mode]
    size = [202 if int(x[1]) % 2 else 200 for x in fr]
    skip = sum(202 if k % 2 else 200 for k in range(1, int(fr[0][1])))
    n = skip + sum(size)
    for t in range(len(s.ticks)):                       # volumes as the console works them out
        k, row = s.ticks[t]
        s.ticks[t] = (k, [(a, st, (int(round(v * 255 / 64)) * mult[mode][stream[order.index(c)]] >> 8) * 64) for c, (a, st, v) in enumerate(row)])
    v = s.voices(secs + 2)[order]
    acc = np.stack([sum(v[j] for j in range(8) if stream[j] == k) for k in range(ns)]).astype(np.int64)[:, skip:n]
    b = [bytes.fromhex(x[4]) for x in fr]
    assert [int(x[1]) for x in fr] == list(range(int(fr[0][1]), int(fr[0][1]) + len(fr)))
    if mode != 1:
        got = np.concatenate([np.frombuffer(x[:size[i]], np.uint8) for i, x in enumerate(b)])
        e = abs(got.astype(int) - (acc[0] + 0x8080 >> 8 & 255))
        bad = [int((e > 0).sum())]
        off = int(e.max())
    else:
        bad, off = [], 0
    if mode:
        w = np.concatenate([np.frombuffer(x[size[i] if mode == 2 else 0:], np.uint8).reshape(-1, 4) for i, x in enumerate(b)])
        lo = np.stack([w & 15, w >> 4], 1).reshape(-1, 4)
        if mode == 1:
            bad += [int((lo[:, k] != (acc[k] + 0x8800 >> 12 & 15)).sum()) for k in range(4)]
        else:
            bad.append(int((lo[:, 0] * 16 + lo[:, 2] != (acc[1] + 0x8080 >> 8 & 255)).sum()))
    load = np.array([int(x[2]) for x in fr])
    pos = [x[2:] for x in out if x.startswith("I ")]
    return "%-9s way %d: %d samples, wrong ones per stream %s%s; processor %2.0f%% on average, %2.0f%% at most; late frames %s; waveform changes at place:time %s" % (
        name, mode + 1, n - skip, bad, " (off by %d at most)" % off if off else "", load.mean() / 2.01, load.max() / 2.01, fr[-1][3], pos[:5])


def main():
    import re
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 20
    names = sys.argv[2:] or ["STEREOMA", "CLTRFNK", "TIME", "DYNAMIX"]
    text = Path(__file__).with_name("mixtest.py").read_text()
    all_ = re.findall(r"\b([A-Z0-9]+)=\"", text)
    with ProcessPoolExecutor(5) as ex:
        for t in ex.map(one, [(n, all_.index(n), len(all_), m, secs) for n in names for m in (0, 1, 2)]):
            print(t, flush=True)


if __name__ == "__main__":
    main()
