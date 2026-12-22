#!/usr/bin/env python3
"""Plays every song of PDMUSIC.pce in Mesen and compares the PSG with Furnace, tick by tick.

    python pce/tools/check_player.py [song number ...] [--ticks 600]

Compared after each tick: every channel's period, volume, pan, noise and wave. The last two
numbers are about clicks: how often a wave loaded into a sounding note starts at the step (of 32)
the old one had reached, in the first 600 ticks.
"""
import argparse
import hashlib
import os
import pickle
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import build_jukebox as B
from mus_compile import CPU, PSG, compile_song, find_loop
from pce_trace import trace

MESEN = os.environ.get("MESEN", r"C:\Users\soter\OneDrive\Documents\Mesen.exe")
LUA = """
local song, ticks = @SONG@, @TICKS@
local mem, cpu = emu.memType.pceMemory, emu.cpuType.pce
local f = 0
local out, n, started, sel, wave = {}, 0, false, 0, {}
local function flush() if #out > 0 then print(table.concat(out, "\\n")); out = {} end end
emu.addMemoryCallback(function()              -- mus_play: another song number
  if not started then emu.setState({["cpu.a"] = song}); started = true end
end, emu.callbackType.exec, @PLAY@, @PLAY@, cpu, mem)
emu.addMemoryCallback(function()
  if not started then return end
  n = n + 1
  if n > ticks then flush(); emu.stop(0) end
  local far = n > 1 and n < ticks            -- reading the state is slow: first and last tick only
  out[#out + 1] = far and "T" or "T " .. emu.getState()["masterClock"]
  if #out > 3000 then flush() end
end, emu.callbackType.exec, @TICK@, @TICK@, cpu, mem)
emu.addMemoryCallback(function(a, v)
  if not started or a == 0x801 then return end
  if a == 0x806 then                         -- 32 of these a load: one line
    wave[#wave + 1] = v
    if #wave == 32 then out[#out + 1] = "V " .. table.concat(wave, " "); wave = {} end
    return
  end
  if #wave > 0 then out[#out + 1] = "BROKEN LOAD"; wave = {} end
  if a == 0x800 then sel = v & 7 end
  if a == 0x804 and v == 0x5F and n <= 600 then
    -- Where the old wave is, just before it stops. Mesen's PSG is only as new as the last write to
    -- it, about 115 cycles ago in music.s (57 steps of the channel's timer).
    local s, c = emu.getState(), "psg.channels[" .. sel .. "]."
    local f, t, a = s[c .. "frequency"], s[c .. "timer"], s[c .. "waveAddr"]
    if f == 0 then f = 4096 end
    if t <= 57 then a = a + 1 + (57 - t) // f end
    out[#out + 1] = "O " .. (a & 31)
  elseif a == 0x804 and v ~= 0x1F and v & 0x80 ~= 0 then
    out[#out + 1] = "W 4 " .. v .. " " .. emu.read(@COPY@ + 12, mem)
  else out[#out + 1] = "W " .. (a & 15) .. " " .. v end
end, emu.callbackType.write, 0x800, 0x809, cpu, mem)
emu.addEventCallback(function()
  if started then return end
  f = f + 1
  emu.setInput({i = f % 20 < 10}, 0)
  if f > 900 then print("NEVER STARTED"); emu.stop(1) end
end, emu.eventType.inputPolled)
"""


def labels():
    return {p[2].lstrip("."): int(p[1], 16) for p in map(str.split, (B.OUT / "jukebox.lbl").read_text().splitlines())}


def run(song, ticks):
    lb = labels()
    with tempfile.TemporaryDirectory() as tmp:
        rom, lua = Path(tmp) / f"pcecheck{song}.pce", Path(tmp) / "t.lua"
        rom.write_bytes((B.PCE / "bin/PDMUSIC.pce").read_bytes())
        s = LUA
        for k, v in dict(SONG=song, TICKS=ticks + 1, PLAY=lb["mus_play"], TICK=lb["irq_tick"], COPY=lb["copy"]).items():
            s = s.replace(f"@{k}@", str(v))
        lua.write_text(s)
        return subprocess.run([MESEN, "--testrunner", str(rom), str(lua)], capture_output=True, text=True,
                              timeout=300).stdout.splitlines()


def expected(fur, ticks):
    """per tick, {channel: (period, r4, pan, noise, wave)}"""
    _, tr = trace(fur)
    loop = find_loop(tr)
    if not ticks:                                        # to the end, or a little into the second round
        ticks = loop[0] + loop[1] + 150 if loop else len(tr)
    st = {c: [0, 0, 255, 0, None] for c in PSG}
    out = []
    for k in range(ticks):
        n = k
        if loop and k >= loop[0] + loop[1]:
            n = loop[0] + (k - loop[0]) % loop[1]
        elif n >= len(tr) - 1:
            break
        for c, a, v in tr[n].writes:
            if c not in st:
                continue
            s = st[c]
            if a == "wave":
                s[4] = v[0]
                if v[1] is not None:
                    s[1] = v[1]
            elif a == 2:
                s[0] = s[0] & 0xF00 | v
            elif a == 3:
                s[0] = s[0] & 255 | (v & 15) << 8
            elif a in (4, 5, 7):
                s[{4: 1, 5: 2, 7: 3}[a]] = v
        out.append({c: tuple(s) for c, s in st.items()})
    return out, tr, loop


def same_wave(got, want):
    if want is None or got is None:
        return got == want
    return len(got) == 32 and any(got == want[i:] + want[:i] for i in range(32))


def check(job):
    """results are kept: a song is only played again when it, the player or this test changed"""
    song, fur, ticks = job
    key = hashlib.sha256(repr((ticks, fur.stem)).encode())
    c = compile_song(fur)
    key.update(repr((c["data"], c["streams"], c["step"], c["split"], list(c["waves"]))).encode())
    for f in (B.PCE / "src/music.s", B.PCE / "src/jukebox.s", Path(__file__), Path(B.__file__)):
        key.update(f.read_bytes())
    hit = B.OUT / "checked" / (key.hexdigest()[:24] + ".pkl")
    if hit.exists():
        return (song, fur) + pickle.loads(hit.read_bytes())
    res = play(job)
    if res[2] >= res[3]:                                 # not when Mesen gave up
        hit.parent.mkdir(exist_ok=True)
        hit.write_bytes(pickle.dumps(res[2:]))
    return res


def play(job):
    song, fur, ticks = job
    want, tr, loop = expected(fur, ticks)
    lines = run(song, len(want))
    st, sel = {c: [0, 0, 255, 0, None] for c in range(6)}, 0
    load, n, bad, first = None, -1, 0, ""
    jumps, phase, old, fresh = [], {}, 0, {c: True for c in range(6)}
    t0 = last = None
    at = 0

    def compare():
        nonlocal bad, first
        if n < 0 or n >= len(want):
            return
        for c in PSG:
            g, w = st[c], want[n][c]
            quiet = loop and not loop[2] and not (g[1] | w[1]) & 31     # off, or on at volume 0
            if tuple(g[:4]) != w[:4] and not quiet or not same_wave(g[4], w[4]):
                bad += 1
                if not first:
                    first = f"tick {n} channel {c + 1}: {g[:4]} instead of {list(w[:4])}, wave {'ok' if same_wave(g[4], w[4]) else 'differs'}"
    for line in lines:
        p = line.split()
        if p[0] == "T":
            compare()
            n += 1
            if len(p) > 1:
                last, at = int(p[1]) / 3, n              # master clock -> CPU cycles
                if t0 is None:
                    t0 = last
        elif p[0] == "V":
            load = tuple(map(int, p[1:]))
            st[sel][4] = load
        elif p[0] == "BROKEN":
            bad += 1
            first = first or f"tick {n}: a wave load of the wrong length"
        elif p[0] == "O":
            old = int(p[1])
        elif p[0] == "W" and n >= 0:
            a, v = int(p[1]), int(p[2])
            s = st[sel]
            if a == 0:
                sel = v & 7
            elif a == 4:
                if v == 0x5F:
                    pass
                elif v == 0x1F:
                    load = []
                else:
                    if load is not None and len(load) == 32:
                        now = int(p[3])
                        reset = n < min(len(want), len(tr)) and (sel, "reset", None) in tr[n].writes
                        if not fresh[sel] and s[1] & 31 and not s[3] & 128 and not reset and n < 600:
                            jumps.append((now - phase[sel] - old + 16) % 32 - 16)
                        phase[sel], fresh[sel] = now, False
                        load = None
                    if not v & 128:
                        fresh[sel] = True
                    s[1] = v
            elif a in (2, 3, 5, 7):
                if a == 2:
                    s[0] = s[0] & 0xF00 | v
                elif a == 3:
                    s[0] = s[0] & 255 | (v & 15) << 8
                else:
                    s[{5: 2, 7: 3}[a]] = v
    done = n if n < len(want) else len(want)
    hz = at / ((last - t0) / CPU) if at else 0
    return song, fur, done, len(want), bad, first, hz, tr[0].hz, loop, jumps, lines[:3]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("songs", nargs="*", type=int)
    ap.add_argument("--ticks", type=int, default=0, help="default: just past the loop")
    a = ap.parse_args()
    files = B.song_files()
    jobs = [(i, files[i], a.ticks) for i in (a.songs or range(len(files)))]
    fails = 0
    with ThreadPoolExecutor(10) as pool:
        for song, fur, done, total, bad, first, hz, want, loop, jumps, head in pool.map(check, jobs):
            uneven = loop and not loop[2]                # its loop is a tick off, see mus_compile.py
            ok = done >= total and bad <= (8 if uneven else 0)
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {song:2} {fur.parent.name[5:]:7} {fur.stem:22} {done}/{total} ticks, {bad} differ, {hz:.3f} Hz (Furnace {want:.3f}), "
                  f"phase right in {100 * sum(j == 0 for j in jumps) / max(1, len(jumps)):.0f} %, within 1 step {100 * sum(abs(j) < 2 for j in jumps) / max(1, len(jumps)):.0f} % of {len(jumps)}"
                  + ("" if not bad and ok else f"   <-- {first or head}"))
    raise SystemExit(f"{fails} of {len(jobs)} songs failed" if fails else 0)


if __name__ == "__main__":
    main()
