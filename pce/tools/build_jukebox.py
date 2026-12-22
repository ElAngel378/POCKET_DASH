#!/usr/bin/env python3
"""Builds pce/bin/PDMUSIC.pce, the music test ROM.

    python pce/tools/build_jukebox.py
"""
import os
import re
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from mus_compile import compile_song, relocate

REPO = Path(__file__).resolve().parents[2]
PCE = REPO / "pce"
OUT = REPO / ".cache/pce_build"
CC65 = Path(os.environ.get("CC65_BIN", REPO.parent / "famidash-main/BIN"))
PAGE, WINDOW, BASE = 0x2000, 0x8000, 0x4000
SONGS = PCE / "music_smooth"
TITLES = {"ToE": "Theory of Everything", "toe2": "Theory of Everything 2", "timemachine": "Time Machine",
          "Xstep": "xStep", "Ultimate": "Ultimate Destruction"}

CFG = """
MEMORY {
    ZP:  start = $00, size = $100, type = rw;
    RAM: start = $2200, size = $1E00, type = rw;
    ROM: start = $E000, size = $1FF6, fill = yes, fillval = $FF, file = %%O;
    VEC: start = $FFF6, size = $0A, fill = yes, file = %%O;
}
SEGMENTS {
    ZEROPAGE: load = ZP, type = zp;
    BSS:      load = RAM, type = bss, define = yes;
    CODE:     load = ROM, type = ro;
    RODATA:   load = ROM, type = ro;
    VECTORS:  load = VEC, type = ro;
}
SYMBOLS { __WAVE_BANK__: type = export, value = %d; }
"""


def title(stem):
    t = TITLES.get(stem) or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem.replace("_", " "))
    return t.upper()


def glyphs(text):
    """the game font's tiles: digits from 3, letters from 13"""
    return [0 if c == " " else 2 if c == "/" else 3 + int(c) if c.isdigit() else 13 + ord(c) - 65
            for c in text]


def byte_lines(data, op=".byte"):
    return "\n".join(f"        {op} " + ", ".join(map(str, data[i:i + 16])) for i in range(0, len(data), 16))


def song_files():
    """in the ROM's order"""
    return sorted(SONGS.glob("*.fur"), key=lambda f: title(f.stem))


def pack_songs(files, first=1):
    """(ROM banks from bank `first` on, the tables music.s wants, the waves' bank, a summary)"""
    with ProcessPoolExecutor(8) as pool:
        songs = list(pool.map(compile_song, files))
    waves = {}
    ids = [[waves.setdefault(w, len(waves)) for w in s["waves"]] for s in songs]
    if len(waves) > 8192:
        raise SystemExit("more than 8192 waves")

    rom, places = bytearray(), []                       # everything after the first 8 KB
    for s, f, names in zip(songs, files, ids):
        if len(rom) % PAGE + len(s["data"]) > WINDOW:
            rom += bytes(-len(rom) % PAGE)
        if len(s["data"]) > WINDOW:
            raise SystemExit(f"{f}: {len(s['data'])} bytes, over 32 KB")
        base = BASE + len(rom) % PAGE
        places.append((first + len(rom) // PAGE, base))
        rom += relocate(s, base, names)
    rom += bytes(-len(rom) % PAGE)
    wave_bank = first + len(rom) // PAGE
    for w in waves:
        rom += bytes(w)
    rom += bytes(-len(rom) % PAGE)

    col = lambda name, v: f"{name}:\n{byte_lines(v)}\n"
    ptrs = [base + a for (_, base), s in zip(places, songs) for a, _ in s["streams"]]
    rots = [base + r for (_, base), s in zip(places, songs) for _, r in s["streams"]]
    if len(ptrs) > 256:
        raise SystemExit("more than 64 songs: the pointer tables need a wider index")
    text = '.setcpu "huc6280"\n.export song_bank, song_step, song_whole, song_split\n'
    text += ".export song_ptr_lo, song_ptr_hi, song_rot_lo, song_rot_hi\n"
    text += '.segment "RODATA"\n'
    text += col("song_bank", [b for b, _ in places]) + col("song_step", [s["step"] & 255 for s in songs])
    text += col("song_whole", [s["step"] >> 8 for s in songs]) + col("song_split", [s["split"] for s in songs])
    for name, v in (("ptr", ptrs), ("rot", rots)):
        text += col(f"song_{name}_lo", [x & 255 for x in v]) + col(f"song_{name}_hi", [x >> 8 for x in v])
    info = (f"{len(songs)} songs, {len(waves)} waves", f"longest song {max(len(s['data']) for s in songs)} bytes")
    pack_songs.hz = [s["hz"] for s in songs]
    return rom, text, wave_bank, info


def font():
    f = re.findall(r"0x([0-9A-Fa-f]{2})", (REPO / "src/graphics/Font.c").read_text().split("{", 1)[1])
    return [int(x, 16) for x in f[:39 * 16]]


def link(name, sources, rom, wave_bank):
    """assembles and links, puts the code before the banks in `rom` and writes pce/bin/<name>.pce -> KB used, KB"""
    (OUT / "pce.cfg").write_text(CFG % wave_bank)
    objs = []
    stem = name.lower()
    for src in sources:
        objs.append(OUT / f"{stem}_{src.stem}.o")
        subprocess.run([CC65 / "ca65.exe", "-g", "-I", OUT, "-I", PCE / "src", "-l", OUT / f"{stem}_{src.stem}.lst",
                        src, "-o", objs[-1]], check=True)
    subprocess.run([CC65 / "ld65.exe", "-C", OUT / "pce.cfg", *objs, "-o", OUT / f"{stem}.bin",
                    "-m", OUT / f"{stem}.map", "-Ln", OUT / f"{stem}.lbl"], check=True)
    rom = (OUT / f"{stem}.bin").read_bytes() + rom
    size = 1 << 18
    while size < len(rom):
        size *= 2
    (PCE / "bin").mkdir(exist_ok=True)
    (PCE / f"bin/{name}.pce").write_bytes(rom + bytes([255]) * (size - len(rom)))
    return len(rom) // 1024, size // 1024


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    files = song_files()
    stems = [f.stem for f in files]
    rom, text, wave_bank, info = pack_songs(files)
    text += ".export names_lo, names_hi, font, title\n"
    text += "names_lo: .lobytes " + ", ".join(f"n{i}" for i in range(len(stems))) + "\n"
    text += "names_hi: .hibytes " + ", ".join(f"n{i}" for i in range(len(stems))) + "\n"
    for i, x in enumerate(stems):
        text += f"n{i}:\n{byte_lines(glyphs(title(x)) + [255])}\n"
    text += f"title:\n{byte_lines(glyphs('POCKET DASH MUSIC TEST') + [255])}\n"
    text += f"font:\n{byte_lines(font())}\n"
    (OUT / "tables.s").write_text(text)
    (OUT / "songs.inc").write_text(f"SONGS = {len(stems)}\n.import title\n")
    used, size = link("PDMUSIC", (PCE / "src/jukebox.s", PCE / "src/music.s", OUT / "tables.s"), rom, wave_bank)
    print(f"{info[0]}, {used} KB of a {size} KB card; {info[1]}")


if __name__ == "__main__":
    main()
