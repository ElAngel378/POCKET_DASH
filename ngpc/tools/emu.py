"""The console without a window: NgpCraft's emulator core (its own BIOS). e = Emu(); e.run(60); e.w("cam_px"); e.shot("x.png")"""
import re
import sys
from pathlib import Path

import kit
sys.path.insert(0, str(kit.EMU))
from core import native

NG = Path(__file__).resolve().parents[1]
BIOS = (kit.EMU / "hle_bios" / "bios_hle.bin").read_bytes()
UP, DOWN, LEFT, RIGHT, A, B, START = 1, 2, 4, 8, 16, 32, 64


class Emu:
    def __init__(self, rom=NG / "bin" / "POCKETDASH.ngc", sym=NG / "build" / "game.sym"):
        self.m = native.NativeMachine(Path(rom).read_bytes(), bios=BIOS)
        self.m.reset(real_bios=False)
        self.m.set_timing_silicon()     # (as measured on the console: slower than the core's own)
        self.sym = {n: int(a, 16) for a, n in (l.split() for l in Path(sym).read_text().splitlines())} if Path(sym).exists() else {}
        self.keys = 0

    def at(self, a):
        return self.sym[a] if isinstance(a, str) else a

    def r(self, a, i=0):
        return self.m.read(self.at(a) + i, 1)[0]

    def w(self, a, i=0):
        return int.from_bytes(self.m.read(self.at(a) + i, 2), "little")

    def set(self, a, v, n=1):
        self.m.write(self.at(a), v.to_bytes(n, "little"))

    def run(self, frames=1, keys=None):
        if keys is not None:
            self.keys = keys
        s = None
        for _ in range(frames):
            self.m.write(0xB0, bytes([self.keys]))
            s = self.m.run_frames(1)
        return s

    def enter(self, n):
        """through the menus into level n (a number or a name): the game is about to load it"""
        if isinstance(n, str):
            from compare import level_names
            n = level_names().index(n)
        self.run(200)
        for _ in range(60):
            self.set("selected", n)
            self.run(3, A)
            for _ in range(9):
                self.run(1, 0)
                if not self.r("gbc_on"):
                    return self
        raise SystemExit("no level")

    def where(self, pc):
        f = [(a, n) for n, a in self.sym.items() if 0x200000 <= a <= pc]
        a, n = max(f)
        return "%06X %s+%X" % (pc, n, pc - a)

    def image(self):
        import numpy as np
        from PIL import Image
        f = np.array(self.m.framebuffer(), np.uint16).reshape(152, 160)
        return Image.fromarray(np.stack([(f >> s & 15) * 17 for s in (0, 4, 8)], 2).astype(np.uint8))

    def shot(self, path, zoom=2):
        im = self.image()
        im.resize((160 * zoom, 152 * zoom), 0).save(path)
