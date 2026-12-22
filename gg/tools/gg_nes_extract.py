#!/usr/bin/env python3
"""Famidash's NES songs (FamiStudio project) -> music/GameGear/nes/<song>.json.gz, what gg_songs.py
converts for the Game Gear. Only needed when a song changes there: needs FamiStudio 4.5 and Mesen.

    python gg/tools/gg_nes_extract.py music_master.fms [song ...]

One file: the APU writes of every call of the song's player, and which sample is which."""
import gzip, json, re, subprocess, sys, tempfile, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import gg_nes as N
GATE = threading.Semaphore(3)
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "music" / "GameGear" / "nes"
FS = r"C:\Program Files\FamiStudio\FamiStudio.exe"
MESEN = r"C:\Users\soter\OneDrive\Documents\Mesen.exe"
# the game's song: its name in the project
SONGS = {"stereomadness": "Stereo Madness", "backontrack": "Back on Track", "polargeist": "Polargeist",
         "dryout": "Dry Out", "baseafterbase": "Base after Base", "cantletgo": "Can't Let Go", "jumper": "Jumper",
         "timemachine": "Time Machine", "cycles": "Cycles", "xstep": "xStep", "clutterfunk": "Clutterfunk",
         "toe": "Theory of Everything", "electromanadventures": "Electroman Adventures", "clubstep": "Clubstep",
         "electrodynamix": "Electrodynamix", "hexagonforce": "Hexagon Force", "toe2": "TOE 2",
         "deadlocked": "Deadlocked", "ultimate": "ultimatedestruction", "schemingweasel": "Scheming Weasel",
         "menuloop": "Menu Theme", "stayinsideme": "Practice"}
LUA = '''local b={} local f=0
emu.addMemoryCallback(function(a,v) b[#b+1]=string.format("%%02x%%02x",a-0x4000,v) end, emu.callbackType.write, 0x4000, 0x4017)
emu.addEventCallback(function() print("W "..f.." "..table.concat(b,"")) b={} f=f+1 if f>=%d then emu.stop(0) end end, emu.eventType.endFrame)'''


def extract(fms, ident, index, tmp):
    nsf, wav, lua = (Path(tmp) / f"{ident}.{e}" for e in ("nsf", "wav", "lua"))
    for cmd, f in (("nsf-export", nsf), ("wav-export", wav)):
        for _ in range(4):                # (several FamiStudios at once: some write nothing)
            with GATE:
                r = subprocess.run([FS, str(fms), cmd, str(f), f"-export-songs:{index}"], capture_output=True, text=True)
            if f.exists():
                break
        else:
            raise SystemExit(f"{ident}: no {cmd}: {r.stdout[-300:]}")
    import wave
    with wave.open(str(wav)) as w:
        secs = w.getnframes() / w.getframerate()
    lua.write_text(LUA % int((secs + 1.5) * N.FPS))
    r = subprocess.run([MESEN, "--testrunner", str(nsf), str(lua)], capture_output=True, text=True, timeout=400)
    fr = {}
    for l in r.stdout.splitlines():
        if l.startswith("W "):
            _, f, h = l.split(" ")
            fr[int(f)] = [(int(h[k:k + 2], 16), int(h[k + 2:k + 4], 16)) for k in range(0, len(h), 4)]
    log = N.calls([fr[k] for k in sorted(fr)])
    # the samples, by their bytes in the file
    keys, names, data = {k for k in N.replay(log)[1] if k}, {}, nsf.read_bytes()[128:]
    for name, h in N.SAMPLES.items():
        b = bytes.fromhex(h)
        at = data.find(b)
        while at >= 0:
            for _, a, n in keys:
                if n * 16 + 1 == len(b) and (at - a * 64) % 4096 == 0:
                    names["%d,%d" % (a, n)] = name
            at = data.find(b, at + 1)
    log = log[next(i for i, w in enumerate(log) if any(a == 8 for a, _ in w)):]
    k = N.replay(log)[1]
    lost = sum(q is not None and "%d,%d" % q[1:] not in names for q in k)
    OUT.mkdir(parents=True, exist_ok=True)
    d = json.dumps(dict(seconds=round(secs, 3), samples=names, log=["".join("%02x%02x" % x for x in w) for w in log]))
    (OUT / f"{ident}.json.gz").write_bytes(gzip.compress(d.encode(), 9, mtime=0))
    return f"{ident:22}{secs:6.1f} s, {len(log)} calls, samples {sorted(names.values())}, unknown hits {lost}"


def main():
    fms, want = sys.argv[1], sys.argv[2:] or list(SONGS)
    with tempfile.TemporaryDirectory() as t:
        txt = Path(t) / "p.txt"
        subprocess.run([FS, fms, "famistudio-txt-export", str(txt)], capture_output=True, check=True)
        names = re.findall(r'^\tSong Name="([^"]*)"', txt.read_text(encoding="utf8"), re.M)
        with ThreadPoolExecutor(7) as ex:
            for l in ex.map(lambda i: extract(fms, i, names.index(SONGS[i]), t), want):
                print(l, flush=True)


if __name__ == "__main__":
    main()
