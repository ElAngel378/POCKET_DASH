"""What Furnace writes to the PC Engine chip, tick by tick (exe: build_trace.sh)."""
import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CACHE = REPO / ".cache/pce_trace"
FURNACE = CACHE / "furnace.exe"
MSYS = r"C:\msys64\ucrt64\bin"


class Tick:
    __slots__ = ("hz", "writes", "loop")

    def __init__(self, hz):
        self.hz, self.writes, self.loop = hz, [], False


def trace(fur, loops=1):
    """(writes before the first tick, [Tick]); every write is (channel, register, value).

    A wave load is one entry, (channel, "wave", (the 32 steps from phase 0, volume written after it
    or None)); (channel, "reset", None) means the note starts its wave from the beginning.
    """
    fur = Path(fur).resolve()
    key = hashlib.sha256(fur.read_bytes() + bytes([loops])).hexdigest()[:20]
    hit = CACHE / f"{key}.txt"
    if not hit.exists():
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "t.txt"
            env = dict(os.environ, FUR2GB_GB_TRACE=str(raw), PATH=MSYS + os.pathsep + os.environ["PATH"])
            r = subprocess.run([str(FURNACE), "-noreport", "-loglevel", "error", "-output", str(Path(tmp) / "x.wav"),
                                "-loops", str(loops), str(fur)], env=env, capture_output=True, text=True, timeout=300)
            if r.returncode or not raw.exists():
                raise RuntimeError(f"{fur.name}: Furnace failed: {r.stdout}{r.stderr}")
            part = hit.with_suffix(f".{os.getpid()}")
            part.write_bytes(raw.read_bytes())
            part.replace(hit)
    init, ticks, sel, load = [], [], 0, None
    for line in hit.read_text().splitlines():
        p = line.split()
        if p[0] == "W":
            a, v = int(p[1], 16), int(p[2], 16)
            out = ticks[-1].writes if ticks else init
            if a == 0:
                sel = v & 7
            elif load and len(load[2]) < 34:
                if a != (4 if len(load[2]) < 2 else 6) or sel != load[0]:
                    raise ValueError(f"{fur.name}: a write inside a wave load")
                load[2].append(v)
                if len(load[2]) == 34:
                    w = load[2][2:]
                    out.append((sel, "wave", (tuple(w[(i - load[1]) % 32] for i in range(32)), None)))
                    load = (load[0], load[1], load[2], len(out))
            else:
                if load and len(load) == 4 and a == 4 and sel == load[0] and len(out) == load[3] and v & 0x80:
                    out[-1] = (sel, "wave", (out[-1][2][0], v))
                else:
                    out.append((sel, a, v))
                load = None
        elif p[0] == "V":
            load = (int(p[1]), int(p[2]), [])
        elif p[0] == "Z":
            ticks[-1].writes.append((int(p[1]), "reset", None))
        elif p[0] == "T":
            ticks.append(Tick(float(p[1])))
        elif p[0] == "R":
            ticks[-1].hz = float(p[4])
        elif p[0] == "L":
            ticks[-1].loop = True
    return init, ticks
