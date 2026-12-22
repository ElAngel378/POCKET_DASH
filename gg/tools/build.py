#!/usr/bin/env python3
"""Build the Game Gear speed test. Usage: python gg/tools/build.py NAME [-DFLAG...] -> gg/build/NAME.gg
Data objects are kept between builds; NAME's code objects have their own folder."""
import hashlib, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
LCC = "C:/gbdk/bin/lcc.exe"
INC = ["-mz80:gg", "-Igg/include", "-Iinclude", "-Wp-include", "-Wpgg_look.h", "-Wf--opt-code-speed"]


def run(a):
    r = subprocess.run([LCC] + a, cwd=ROOT, capture_output=True, text=True)
    t = (r.stdout + r.stderr).strip()
    if r.returncode:
        raise SystemExit(t)
    return t


def main():
    name, flags = sys.argv[1], sys.argv[2:]
    flags.append("-Wf--max-allocs-per-node%d" % (2000 if "--fast" in flags else 50000))   # --fast: to try things
    flags = [f for f in flags if f != "--fast"]
    subprocess.run([sys.executable, str(ROOT / "gg/tools/shared.py")], check=True)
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
        o = d / (c.stem + ".o")
        key = d / (c.stem + ".key")
        h = hashlib.sha256(repr(flags).encode() + c.read_bytes() + b"".join(
            f.read_bytes() for f in [ROOT / "gg/gen/shared.h", *sorted((ROOT / "gg/include").rglob("*.h"))])).hexdigest()
        if not o.exists() or not key.exists() or key.read_text() != h:
            jobs.append(INC + flags + ["-c", "-o", str(o), c.relative_to(ROOT).as_posix()])
            keys.append((key, h))
        objs.append(str(o))
    with ThreadPoolExecutor(6) as ex:
        for t in ex.map(run, jobs):
            if t:
                print(t)
    for key, h in keys:
        key.write_text(h)
    lk = d / "files.lk"
    lk.write_text("\n".join(objs))
    rom = ROOT / "gg/build" / (name + ".gg")
    print(run(["-mz80:gg", "-Wl-m", "-Wl-j", "-Wm-yo4", "-Wl-f" + str(lk), "-o", str(rom)]))
    # banks 2 on: the converted data as they are
    d = rom.read_bytes()[:32768].ljust(32768, b"\xff") + (ROOT / "gg/gen/data.bin").read_bytes()
    size = 65536
    while size < len(d):
        size *= 2
    rom.write_bytes(d.ljust(size, b"\xff"))


main()
