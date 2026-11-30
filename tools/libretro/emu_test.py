"""Run Pocket Dash headless on libretro cores (mGBA, Gambatte, SameBoy) to test emulator differences.

Cores: put <core>_libretro.dll in tools/libretro/cores/ (Windows builds from
https://buildbot.libretro.com/nightly/windows/x86_64/latest/, e.g. mgba_libretro.dll.zip). The folder is
not in git.

  python tools/libretro/emu_test.py read mgba bin/POCKETDASH.gb _fur_zalt
        reads a byte (a symbol from bin/POCKETDASH.noi, or an address like 0xFFEF) after --frames frames
  python tools/libretro/emu_test.py watch gambatte bin/POCKETDASH.gb 0xFFEF --frames 360 --every 30
        prints the byte every --every frames
  python tools/libretro/emu_test.py wav sameboy bin/POCKETDASH.gb out.wav --skip 240 --seconds 20
        records the sound (after skipping --skip frames)
  python tools/libretro/emu_test.py shot mgba bin/POCKETDASH.gb out.png --frames 300 --keys START
        screenshot; --keys are held for the whole run (A B START SELECT UP DOWN LEFT RIGHT)

Quirks:
- mGBA exposes memory only after the first frame (handled: at least one frame runs).
- SameBoy plays its boot animation first: read game state after ~240-300 frames.
- Each core mixes at its own level and sample rate (Gambatte 32768, mGBA 131072, SameBoy 2097152):
  compare normalised loudness, silent frames or spectra, never raw volume.
- This mGBA core did not reproduce desktop mGBA 0.10.5's zombie probe failure (2026-11-30). For mGBA
  questions, also check the byte in mGBA's Tools -> memory view.

Test ROMs: build one file with extra -D flags and link into another file with the makefile's link
line (`make -n bin/POCKETDASH.gb` prints it), so bin/ isn't touched (the user's emulator may have it
open). Example: music_select.c with -DSONG_TEST=<id> played a song on the title screen with only the
noise channel (fur_mute = 0x07) for the Gambatte noise comparison.
"""
import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lr import Core  # noqa: E402

ROOT = HERE.parent.parent


def address(text, rom):
    if re.fullmatch(r"(0x)?[0-9A-Fa-f]+", text) and (text.startswith("0x") or len(text) == 4):
        return int(text, 16)
    noi = Path(rom).with_suffix(".noi")
    if not noi.exists():
        noi = ROOT / "bin" / "POCKETDASH.noi"
    syms = dict(re.findall(r"DEF (\S+) (0x[0-9A-Fa-f]+)", noi.read_text()))
    name = text if text in syms else "_" + text
    if name not in syms:
        sys.exit("no symbol %s in %s" % (text, noi))
    return int(syms[name], 16)


def start(core, rom):
    dll = HERE / "cores" / ("%s_libretro.dll" % core)
    if not dll.exists():
        sys.exit("missing %s (see the top of this file)" % dll)
    work = HERE / "run"
    work.mkdir(exist_ok=True)
    return Core(str(dll), str(Path(rom).resolve()), str(work))


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("action", choices=["read", "watch", "wav", "shot"])
    p.add_argument("core", help="mgba, gambatte, sameboy (cores/<core>_libretro.dll)")
    p.add_argument("rom")
    p.add_argument("target", help="symbol or address (read, watch), or output file (wav, shot)")
    p.add_argument("--frames", type=int, default=300)
    p.add_argument("--every", type=int, default=30)
    p.add_argument("--skip", type=int, default=240)
    p.add_argument("--seconds", type=float, default=20)
    p.add_argument("--keys", nargs="*", default=[])
    a = p.parse_args()

    c = start(a.core, a.rom)
    if a.action == "read":
        addr = address(a.target, a.rom)
        c.run(max(1, a.frames), a.keys)
        print("%s 0x%04X = 0x%02X" % (a.core, addr, c.rd(addr)))
    elif a.action == "watch":
        addr = address(a.target, a.rom)
        c.run(1)
        for f in range(a.every, a.frames + 1, a.every):
            c.run(a.every, a.keys)
            print("frame %d: 0x%02X" % (f, c.rd(addr)))
    elif a.action == "wav":
        c.run(max(1, a.skip), a.keys)
        c.audio.clear()
        c.run(int(a.seconds * 60), a.keys)
        print("%s: %s, %d Hz" % (a.core, a.target, c.wav(a.target)))
    else:
        c.run(max(1, a.frames), a.keys)
        c.png(a.target)
        print("%s: %s" % (a.core, a.target))


if __name__ == "__main__":
    main()
