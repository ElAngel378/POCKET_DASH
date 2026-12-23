#!/usr/bin/env python3
"""The sound ROM. A level's song is Geometry Dash Advance's module (ws/music), played by ws/tools/xm.py into one recording: the
console's ADPCM-B channel, 4 bits a sample, plays it without the 68000. Its speed is the level's (ws/tools/music.py TEMPO: made for
59.70 frames a second, here there are 59.19). The recordings (play, quit, complete) and the crash: ADPCM-A, 18.5 kHz.
Writes neogeo/gen/sound.bin, samples.inc. Usage: python neogeo/tools/music.py"""
import hashlib
import importlib.util
import os
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
GEN = ROOT / "neogeo" / "gen"
KIT = Path(os.environ.get("NGDEVKIT", "C:/msys64/opt/ngdevkit/ucrt64"))


def module(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    sys.modules[name] = m
    s.loader.exec_module(m)
    return m


sys.path.insert(0, str(ROOT / "ws" / "tools"))
import xm
WM = module("ws_music", ROOT / "ws" / "tools" / "music.py")
HZ, STEP_B = 20000, round(20000 * 65536 / (8e6 / 144))         # the songs' samples a second; ADPCM-B's number for it
RATE_A = 8e6 / 432
FRAMES = 6e6 / (384 * 264) / (12000 / 201)                      # this console's frames to the WonderSwan's


MORE = ["menuloop", "stayinsideme"]           # besides the levels': the menus', practice mode's
HZ_OF = dict(stayinsideme=12000)     # (so that all fit into 16 MB)


def tool():
    return module("adpcmtool", KIT / "bin" / "adpcmtool.py")


def pack(v, size=256):
    v = list(v) + [0] * (len(v) & 1)
    d = bytes(v[i] << 4 | v[i + 1] for i in range(0, len(v), 2))
    return d + bytes([0x80]) * (-len(d) % size)


def song(name, HZ=HZ):
    """-> (ADPCM-B bytes, text)"""
    mod = WM.MODULES[name]
    key = hashlib.sha256((ROOT / "ws/music" / (mod + ".xm")).read_bytes() + b"".join(Path(p).read_bytes() for p in (__file__, xm.__file__, WM.__file__))).digest()
    f = GEN / ("song_%s.bin" % mod)
    key = hashlib.sha256(key + bytes([HZ // 250])).digest() if HZ != 20000 else key
    if f.exists() and f.read_bytes()[:32] == key:
        return f.read_bytes()[32:]
    xm.RATE = HZ
    tempo, late = WM.TEMPO.get(mod, (1.0, 0))
    s = xm.Song(ROOT / "ws" / "music" / (mod + ".xm"), best=4.0, tempo=tempo * FRAMES)
    if mod in WM.CUT:
        a, b = WM.CUT[mod]
        del s.ticks[a:b]
    mix = s.voices().sum(0)
    skip = int(late * HZ / 1000)
    mix = mix[skip:] if skip > 0 else np.concatenate([np.zeros(-skip), mix])
    # as loud as it goes, the loudest moments taken back
    n = HZ // 100
    mix = np.pad(mix, (0, -len(mix) % n))
    peak = np.abs(mix.reshape(-1, n)).max(1)
    top = np.percentile(peak, 97)
    g = np.minimum(1, top / np.maximum(peak, 1))
    for i in range(1, len(g)):
        g[i] = min(g[i], g[i - 1] + .01)
    for i in range(len(g) - 2, -1, -1):
        g[i] = min(g[i], g[i + 1] + .1)
    t = np.interp(np.arange(len(mix)), np.arange(len(g)) * n, np.minimum(g, np.append(g[1:], 1)))
    out = np.clip(np.round(mix * t / top * 26000), -32000, 32000).astype(int).tolist()
    d = pack(tool().ym2610_adpcmb().encode(out))
    f.write_bytes(key + d)
    return d


def short(y, rate):
    """a recording at `rate`, as loud as it goes -> ADPCM-A"""
    y = np.asarray(y, float)
    y = np.interp(np.arange(0, len(y) - 1, rate / RATE_A), np.arange(len(y)), y)
    y = np.round(y * 30000 / np.abs(y).max()).astype(int).tolist()
    return pack(tool().ym2610_adpcma().encode_s16(y))


def crash():
    """the Game Boy's noise (ws/src/music.c noise_step): 5461 steps a second of a 15 bit register, 38 frames, quieter and quieter"""
    reg, bits = 0x7FFF, []
    for _ in range(int(5461 * 38 / 59.73)):
        b = (reg ^ reg >> 1) & 1
        reg = reg >> 1 | b << 14
        bits.append(1. if reg & 1 else -1.)
    vol = [max(0, 15 - (f * 137 >> 8)) / 15 for f in range(39)]
    n = int(RATE_A * 38 / 59.73)
    return [bits[min(int(i * 5461 / RATE_A), len(bits) - 1)] * vol[int(i / RATE_A * 59.73)] for i in range(n)]


def recording(name, file):
    import gbc_tiles as GT
    b = GT.c_bytes((ROOT / "src" / "sfx" / file).read_text(encoding="utf8"), name + "[")
    x = np.array([n for v in b for n in (v >> 4, v & 15)], float)
    return x - x.mean()


def main():
    import re
    songs = (GEN / "songs.txt").read_text().split()
    with ProcessPoolExecutor(5) as ex:
        songs += MORE
        have = [n for n in songs if n in WM.MODULES]
        made = dict(zip(have, ex.map(song, have, [HZ_OF.get(n, HZ) for n in have])))
    names = re.search(r"SOUNDS = (\(.*?\)\))", (ROOT / "ws/tools/looks.py").read_text(), re.S)[1]
    snd = [short(recording(*x), 8192) for x in eval(names)]                    # play, quit, complete
    rom = bytearray()

    def put(d):
        if len(rom) >> 20 != len(rom) + len(d) - 1 >> 20 and len(d) < 1 << 20:  # (ADPCM-A: not over 1 MB's edge)
            rom.extend(bytes(-len(rom) % (1 << 20)))
        a = len(rom)
        rom.extend(d)
        return a >> 8, (len(rom) >> 8) - 1
    t = [";;; Generated by neogeo/tools/music.py - do not edit"] + ["        .equ    STEP_%d, %d" % (h, round(h * 65536000 / (8e6 / 144))) for h in (20, 12)]
    at = {"crash": put(short(crash(), RATE_A)), "quit": put(snd[1]), "complete": put(snd[2]), "play": put(snd[0])}
    where = [put(made[n]) if n in made else None for n in songs]
    t.append("        .macro song_commands")
    t += ["        jp      %s" % ("song_%d" % k if w else "snd_command_unused") for k, w in enumerate(where)]
    t += ["        .endm", "        .macro song_functions"]
    for k, w in enumerate(where):
        if w:
            t.append("song_%d:\n        ld      ix, #table_%d\n        jp      snd_adpcm_b_play_loop" % (k, k))
    t += ["        .endm", "        .macro sample_tables"]
    for k, w in enumerate(where):
        if w:
            t.append("table_%d:\n        .dw     %d, %d, %d\n        .db     0xc0, 0xd0" % (k, w[0], w[1], round(HZ_OF.get(songs[k], HZ) * 65536 / (8e6 / 144))))
    for i, (n, w) in enumerate(at.items()):
        t.append("sample_%s:\n        .dw     %d, %d\n        .db     %d, 0x%x, %d" % (n, w[0], w[1], i, {"crash": 0xC0 | 24}.get(n, 0xDF), 1 << i))
    t.append("        .endm")
    # the Game Boy's numbers of the songs -> ours, those there are for the music room
    fur = (ROOT / "include" / "furnace_songs.h").read_text()
    names = [m.lower() for m in re.findall(r"#define FUR_(\w+) \d+$", fur, re.M) if m not in ("CODE_BANK", "NUM_SONGS")]
    titles = re.findall(r'"([^"]*)"', re.search(r"FUR_SONG_NAMES \{(.*?)\}", fur)[1])
    assert len(names) == len(titles), (names, titles)
    here = [songs.index(n) + 1 if n in made else 0 for n in names]
    room = [i for i, h in enumerate(here) if h]
    (GEN / "songs.h").write_text("/* Generated by neogeo/tools/music.py - do not edit */\n#define FUR_SONGS_HERE %s\n#define MUSIC_ROOM %s\n#define MUSIC_NAMES %s\n#define SFX_FRAMES %s\n#define SONG_PRACTICE %du\n" % (
        ", ".join(map(str, here)), ", ".join(map(str, room)), ", ".join('"%s"' % titles[i] for i in room), ", ".join(str(int(len(s) * 2 / RATE_A * 59.19) + 2) for s in snd), songs.index("stayinsideme") + 1), newline="\n")
    (GEN / "samples.inc").write_text("\n".join(t) + "\n", newline="\n")
    (GEN / "sound.bin").write_bytes(rom)
    print("sound ROM: %d songs, %.1f MB" % (len(made), len(rom) / 1048576))


if __name__ == "__main__":
    main()
