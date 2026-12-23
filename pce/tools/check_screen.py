#!/usr/bin/env python3
"""Plays levels of POCKETDASH.pce in Mesen with random presses and compares the picture (without the sprites), pixel
by pixel, with one drawn here from the level's looks, the background's place and the colour steps.

    python pce/tools/check_screen.py [level ...] [--every 60]

A piece of background refreshed too late (behind the beam), a tile used twice, a late column or row all show as
wrong pixels. Nothing kills in this run. Also reported: dropped frames, tiles without a slot, the CPU's load.
"""
import argparse
import io
import random
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import numpy as np
from PIL import Image

import level_compile as C
import level_pack as L
import play

LUA = """
local past = {}
local g = 0
local keys = "@KEYS@"
emu.addMemoryCallback(function() emu.write(@LVL@, @LEVEL@, M); emu.write(@NOCLIP@, 1, M) end, emu.callbackType.exec, @PLAY@, @PLAY@, cpu, M)
emu.addMemoryCallback(function() g = g + 1; emu.write(@HELD@, keys:sub(g, g) == "1" and 16 or 0, M) end, emu.callbackType.exec, @FRAME@, @FRAME@, cpu, M)
emu.addMemoryCallback(function()
  table.insert(past, 1, @CAM@ .. ":" .. @CAMY@ .. ":" .. @DRIFT@ .. ":" .. @MIRROR@)
  past[9] = nil
end, emu.callbackType.exec, @SHOW@, @SHOW@, cpu, M)
local last = -1
emu.addEventCallback(function()
  if g < 5 then return end
  if g >= last + @EVERY@ and g % @EVERY@ >= @FIRST@ and #past == 8 then
    last = g - g % @EVERY@ + @FIRST@
    print("S " .. g .. " " .. table.concat(past, ",") .. " " .. emu.takeScreenshot():gsub(".", function(c) return string.format("%02x", c:byte()) end))
  end
  if g % 16 == 0 then print("I " .. @CAM@ .. " " .. @BUSY@ .. " " .. @DROPS@ .. " " .. @STARVED@ .. " " .. @MOST@) end
  if g > 200 and @CAM@ >= @END@ then emu.stop(0) end
end, emu.eventType.endFrame)
"""
TOP, VIEW = 8, 224              # the picture's first line in Mesen's screenshots, its lines


@lru_cache(2)
def level(name):
    p = L.pack(name)
    grid = p["grid"] + [[min(y, C.GROUND_ROWS - 1)] * (2 * p["w"]) for y in range(C.GROUND_ROWS + 2)]
    h, w = len(grid), 2 * p["w"]
    tiled, spin = np.zeros((2, h * 8, w * 8), bool)              # spin: what turns is not compared
    pal, obj, solid = np.zeros((h * 8, w * 8), np.int16), np.zeros((h * 8, w * 8), np.int16), np.zeros((h * 8, w * 8), bool)
    rows = C.ground_rows()
    ground = dict(enumerate(map(np.array, list(rows.values())[:C.GROUND_ROWS])))
    ground |= {"edge": ground[0], "fill": np.array(rows["plain"]), "edge turned": np.array(rows["edge turned"])}
    fixed = C.role_sets({t for r in p["grid"] for t in r if isinstance(t, tuple)})[1]
    for y, row in enumerate(grid):
        for x, t in enumerate(row):
            if t is None or t == 0 and y < len(p["grid"]):
                continue
            at = np.s_[y * 8:y * 8 + 8, x * 8:x * 8 + 8]
            if isinstance(t, tuple):
                tiled[at] = True
                s = p["word"][t] >> 12
                pal[at] = s
                obj[at] = np.array([0 if r is None else 4 * (p["sets"][s].index(r) + 1) for r in fixed[t][:64]]).reshape(8, 8)
                spin[at] = len(t) > 64
            else:
                pal[at], solid[at] = len(p["sets"]), True
                obj[at] = ground[t][:, x % 8 * 8:x % 8 * 8 + 8]
    return p, pal, obj, solid, tiled, spin, np.array(C.pattern("parallax_preview.png", 64, 48))


def compare(name, cam, camy, drift, mirror, im):
    """-> (camera x, y, wrong pixels, first wrong line, {9-bit colour: RGB}, the wrong ones)"""
    p, pal, obj, solid, tiled, spin, back = level(name)
    got = (im[..., 0] << 16 | im[..., 1] << 8 | im[..., 2])[TOP:TOP + VIEW]
    xs = np.arange(256) + cam
    view = np.ix_(np.arange(VIEW) + camy, np.minimum(xs, obj.shape[1] - 1))
    o, s, pl, tl, sp = obj[view], solid[view], pal[view], tiled[view], spin[view]
    if mirror:
        o, s, pl, tl = o[:, ::-1], s[:, ::-1], pl[:, ::-1], tl[:, ::-1]
        sp = sp[:, ::-1]
    b = back[np.ix_((np.arange(VIEW) + camy - camy * 5 // 8) % 48, (np.arange(256) + (-drift if mirror else drift)) % 64)]
    index = o + np.where(s, 0, b)
    steps = p["steps"]
    colours = np.array(steps[bisect_right([x[0] for x in steps], cam) - 1][1]).reshape(-1, 16)
    want = np.where(index == 0, colours[0, 0], colours[pl, index])
    seen, wrong = {}, np.zeros((VIEW, 256), bool)
    for v in np.unique(want):
        m = want == v
        val, n = np.unique(got[m], return_counts=True)
        seen[int(v)] = int(val[n.argmax()])
        wrong |= m & (got != val[n.argmax()])
    known, seen = seen, dict(seen)
    common = np.bincount(back.ravel()).argmax()
    still = wrong & tl                        # a tile with a still background (engine.s FLAT)
    for v in np.unique(o[still]):
        for q in np.unique(pl[still & (o == v)]):
            m = still & (o == v) & (pl == q)
            c = int(colours[q, v + common])
            if c not in seen:
                val, k = np.unique(got[m], return_counts=True)
                seen[c] = int(val[k.argmax()])
            wrong &= ~(m & (got == seen[c]))
    wrong &= ~sp
    bad = int(wrong.sum())
    return cam, camy, bad, int(np.argmax(wrong.any(1))) if bad else -1, known, wrong


def judge(job):
    """Mesen's screenshots are up to a few frames old at full speed: the frame of the last 8 that fits best"""
    name, past, png = job
    im = np.array(Image.open(io.BytesIO(bytes.fromhex(png))).convert("RGB")).astype(np.int64)
    best = None
    for q in past.split(","):
        r = compare(name, *map(int, q.split(":")), im)
        if best is None or r[2] < best[2]:
            best = r
        if not r[2]:
            break
    return best


def rom_without_sprites(path):
    d = bytearray(play.ROM.read_bytes())
    at = bytes([0x03, 0x05, 0x13, 0xCC, 0x23, 0x00])
    if d.count(at) != 1:
        raise SystemExit("the picture's switch was not found in the ROM")
    d[d.index(at) + 3] = 0x8C
    path.write_bytes(d)


def run(name, index, every, first, seed=1):
    lb = play.labels()
    a = lambda n: lb[n] + 0x2000 if lb[n] < 256 else lb[n]
    rnd = random.Random(seed)
    keys = ""
    while len(keys) < 6500:
        keys += "0" * rnd.randint(1, 40) + "1" * rnd.choice((1, 3, 6, 12, 30, 70))
    s = LUA
    for k, v in dict(KEYS=keys, LVL=a("lvl"), LEVEL=index, NOCLIP=a("_noclip"), PLAY=lb["play"], FRAME=lb["_game_frame"], HELD=a("held"),
                     SHOW=lb["show_picture"], CAM=play.var(lb, "w:cam"), CAMY=play.var(lb, "w:camy"), DRIFT=play.var(lb, "drift"),
                     MIRROR=play.var(lb, "mirror"), BUSY=play.var(lb, "busy"), DROPS=play.var(lb, "drops"), STARVED=play.var(lb, "starved"),
                     MOST=play.var(lb, "most"), EVERY=every, FIRST=first, END=(level(name)[0]["w"] - 2) * 16 - 258).items():
        s = s.replace(f"@{k}@", str(v))
    out = play.run(9000, extra=s, each=99999, rom=play.OUT / "nosprites.pce")[2]
    shots = [x.split() for x in out if x.startswith("S ")]
    res = [judge((name, x[2], x[3]))[:5] for x in shots]
    return res, [tuple(map(int, x.split()[1:])) for x in out if x.startswith("I ")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("levels", nargs="*")
    ap.add_argument("--every", type=int, default=90)
    a = ap.parse_args()
    built = (play.OUT / "levels.txt").read_text().split()
    rom_without_sprites(play.OUT / "nosprites.pce")
    bad = 0
    with ProcessPoolExecutor(5) as ex:
        jobs = {n: ex.submit(run, n, built.index(n), a.every, 0) for n in a.levels or built}
        for n, j in jobs.items():
            res, info = j.result()
            colours, clash = {}, 0
            for r in res:
                for k, v in r[4].items():
                    clash += colours.setdefault(k, v) != v
            wrong = [r for r in res if r[2]]
            end = (level(n)[0]["w"] - 2) * 16 - 256
            busy = [x[1] for x in info[2:]]
            print(f"{n}: {len(res)} pictures to x {res[-1][0] if res else 0} of {end}, {len(wrong)} wrong, {clash} colours shown two ways; "
                  f"{info[-1][2]} dropped, {info[-1][3]} without a slot, CPU {sum(busy) // len(busy)} % (most {info[-1][4]} %)")
            for r in wrong[:6]:
                print(f"    x {r[0]} y {r[1]}: {r[2]} pixels, first on line {r[3]}")
            bad += bool(wrong or clash or info[-1][2] or info[-1][3] or info[-1][0] < end - 40)
    raise SystemExit(bool(bad))


if __name__ == "__main__":
    main()
