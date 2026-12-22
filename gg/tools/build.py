#!/usr/bin/env python3
"""Build the Game Gear ROM. Usage: python gg/tools/build.py [NAME [-DFLAG...]] -> gg/build/NAME.gg (POCKETDASH.gg)
Data objects are kept between builds; NAME's code objects have their own folder."""
import hashlib, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
LCC = "C:/gbdk/bin/lcc.exe"
DATA_BANK = 16      # gg/tools/convert.py's data; the banks before it: code (menus: gg/tools/menusrc.py)
MENU = ["-mz80:gg", "-Igg/compat", "-Igg/gen/menu", "-Igg/gen", "-Igg/include", "-Iinclude", "-Isrc", "-Isrc/graphics"]
INC = ["-mz80:gg", "-Igg/include", "-Iinclude", "-Wp-include", "-Wpgg_look.h", "-Wf--opt-code-speed"]


FAILED = []         # (every file is tried, so that all errors show)


def run(a):
    r = subprocess.run([LCC] + a, cwd=ROOT, capture_output=True, text=True)
    t = (r.stdout + r.stderr).strip()
    if r.returncode:
        FAILED.append(1)
    return t


def main():
    name, flags = (sys.argv[1:2] or ["POCKETDASH"])[0], sys.argv[2:]
    flags.append("-Wf--max-allocs-per-node%d" % (1000 if "--fast" in flags else 50000))   # --fast: to try things
    flags = [f for f in flags if f != "--fast"]
    subprocess.run([sys.executable, str(ROOT / "gg/tools/shared.py")], check=True)
    subprocess.run([sys.executable, str(ROOT / "gg/tools/menusrc.py")], check=True)
    d = ROOT / "gg/build/obj" / name
    data = ROOT / "gg/build/obj/data"
    d.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)
    jobs, objs, keys = [], [], []
    gen = sorted((ROOT / "gg/gen").glob("*.c"))
    for c in gen:
        o = data / (c.stem + ".o")
        src = max([c.stat().st_mtime] + [b.stat().st_mtime for b in [c.with_suffix(".bin")] if b.exists()])
        if not o.exists() or o.stat().st_mtime < src:
            jobs.append(INC + ["-c", "-o", str(o), c.relative_to(ROOT).as_posix()])
        objs.append(str(o))
    for c in sorted((ROOT / "gg/src").glob("*.c")):
        if c.stem == "shim":
            continue
        o = d / (c.stem + ".o")
        key = d / (c.stem + ".key")
        h = hashlib.sha256(repr(flags).encode() + c.read_bytes() + b"".join(
            f.read_bytes() for f in [ROOT / "gg/gen/shared.h", *sorted((ROOT / "gg/include").rglob("*.h"))])).hexdigest()
        if not o.exists() or not key.exists() or key.read_text() != h:
            jobs.append(INC + flags + ["-c", "-o", str(o), c.relative_to(ROOT).as_posix()])
            keys.append((key, h))
        objs.append(str(o))
    # the menus (SDCC makes wrong assembler of state_menu.c with --opt-code-speed)
    heads = b"".join(f.read_bytes() for g in ("gg/compat", "gg/gen", "gg/gen/menu", "gg/include", "include") for f in sorted((ROOT / g).rglob("*.h")))
    for c in sorted((ROOT / "gg/gen/menu").glob("*.c")) + [ROOT / "gg/src/shim.c"]:
        o, key = data / (c.stem + ".o"), data / (c.stem + ".key")
        opt = [f for f in flags if f == "-DSMS"] + ([] if c.stem == "state_menu" else ["-Wf--opt-code-speed"]) + ["-Wf--max-allocs-per-node%d" % (1000 if "--fast" in sys.argv else 3000)]
        h = hashlib.sha256(repr(opt).encode() + c.read_bytes() + heads).hexdigest()
        if not o.exists() or not key.exists() or key.read_text() != h:
            jobs.append(MENU + opt + ["-c", "-o", str(o), c.relative_to(ROOT).as_posix()])
            keys.append((key, h))
        objs.append(str(o))
    with ThreadPoolExecutor(6) as ex:
        for t in ex.map(run, jobs):
            if t:
                print(t)
    if FAILED:
        raise SystemExit(1)
    for key, h in keys:
        key.write_text(h)
    lk = d / "files.lk"
    lk.write_text("\n".join(objs))
    rom = ROOT / "gg/build" / (name + ".gg")
    rom.unlink(missing_ok=True)
    print(run(["-mz80:gg", "-Wl-m", "-Wl-j", "-Wm-yo%d" % DATA_BANK, "-Wl-f" + str(lk), "-o", str(rom)]))
    # DATA_BANK on: the converted data as they are
    d = rom.read_bytes()[:DATA_BANK * 16384].ljust(DATA_BANK * 16384, b"\xff") + (ROOT / "gg/gen/data.bin").read_bytes() + (ROOT / "gg/gen/looks.bin").read_bytes()
    size = 65536
    while size < len(d):
        size *= 2
    rom.write_bytes(d.ljust(size, b"\xff"))


main()
