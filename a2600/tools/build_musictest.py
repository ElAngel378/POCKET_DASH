#!/usr/bin/env python3
"""Build a2600/bin/musictest.a26 from the songs in a2600/music and check it against Furnace.

    python a2600/tools/build_musictest.py

Needs ca65 / ld65 (CC65_BIN, default ../famidash-main/BIN) and Furnace (tia_song.py)."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import sim2600
import tia_song

REPO = Path(__file__).resolve().parents[2]
A = REPO / "a2600"
CC65 = Path(os.environ.get("CC65_BIN", REPO.parent / "famidash-main/BIN"))
KEYS = "SD"                                              # joystick right: the next one
SONGS = {"S": "StereoMadness", "D": "DryOut"}
LETTERS = {"S": "7C06063C60663C00", "D": "787C666666667C78"}   # (from the bottom line)
HUES = {"S": (0x80, 0x9C, 0xCC), "D": (0x40, 0x3C, 0xFC)}   # sky, bar 1, bar 2


def zones():
    z = [0] * 192                                        # from the top line
    for i in range(64):
        z[24 + i] = 1 + i // 8
    for i in range(24):
        z[112 + i], z[148 + i] = 9, 10
    return bytes(z[::-1]) + bytes(64)


def run(*a):
    r = subprocess.run([str(x) for x in a], cwd=A / "build", capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stdout + r.stderr)


def bank(key):
    b = A / "build"
    regs = tia_song.frames(A / "music" / f"{SONGS[key]}.fur")
    hue, *bright = HUES[key]
    (b / "back.bin").write_bytes(bytes(hue | min(8, (191 - y) // 24) & 14 if y else 0 for y in range(192)) + bytes(64))
    (b / "zone.bin").write_bytes(zones())

    def assemble(at):
        pairs, starts, phr, data = tia_song.pack(regs, at)
        pad = pairs + [(0, 0)] * (tia_song.PAIRS - len(pairs))
        row = lambda v: ", ".join(map(str, v))
        (b / "song.inc").write_text(
            f"SONGS = {len(KEYS)}\nstarts: .word {row(starts)}\nletter: .byte {row(bytes.fromhex(LETTERS[key]))}\n"
            f"bright: .byte {row(bright)}\naudc: .byte {row(c for c, _ in pad)}\n"
            f"audf: .byte {row(f for _, f in pad)}\n"
            f"phlo: .byte {row(a & 255 for a in phr)}\nphhi: .byte {row(a >> 8 for a in phr)}\nstream: .byte {row(data)}\n")
        run(CC65 / "ca65.exe", "-g", "-I", b, "--bin-include-dir", b, "-o", "m.o", A / "src" / "musictest.s")
        run(CC65 / "ld65.exe", "-C", A / "src" / "musictest.cfg", "-Ln", "m.lbl", "-o", "m.bin", "m.o")
        lab = {l.split()[2][1:]: int(l.split()[1], 16) for l in (b / "m.lbl").read_text().splitlines()}
        return lab["stream"], len(data), len(pairs), lab
    at = assemble(0xF400)[0]                             # where the stream lands
    at2, size, n, lab = assemble(at)
    assert at == at2
    rom = (b / "m.bin").read_bytes()
    assert len(rom) == 4096
    print(f"{key}: {len(regs[0])} frames, {size} bytes of music, {n} sounds, {0xFFF4 - at - size} bytes free")
    return rom, regs, lab


def main():
    (A / "build").mkdir(exist_ok=True)
    made = [bank(k) for k in KEYS]
    rom = b"".join(m[0] for m in made) + made[0][0] * (4 - len(made))
    out = A / "bin" / "musictest.a26"
    out.write_bytes(rom)
    ok = True
    for i, (k, m) in enumerate(zip(KEYS, made)):
        ok &= sim2600.check(rom, i, m[1], k, m[2])
    print(out if ok else "CHECK FAILED")
    sys.exit(not ok)


if __name__ == "__main__":
    main()
