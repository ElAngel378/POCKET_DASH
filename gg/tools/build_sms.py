#!/usr/bin/env python3
"""The Master System ROM from the Game Gear's code (-DSMS, see gg/include/sms.h): python gg/tools/build_sms.py
[NAME [-DFLAG...]] -> gg/build/NAME.sms (POCKETDASH.sms). Same data; what its hardware needs otherwise is changed here."""
import re, struct, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import sms_colours as SC
ROOT = Path(__file__).resolve().parents[2]
name = (sys.argv[1:2] or ["POCKETDASH"])[0]
p = ROOT / "gg/build" / name
p.with_suffix(".sms").unlink(missing_ok=True)
subprocess.run([sys.executable, str(ROOT / "gg/tools/build.py"), name, "-DSMS", *sys.argv[2:]], check=True)
d = bytearray(p.with_suffix(".gg").read_bytes())
sym = {m[1]: int(m[2], 16) for m in re.finditer(r"DEF (\w+) 0x([0-9A-Fa-f]+)", p.with_suffix(".noi").read_text())}
assert sym["s__GSINIT"] + sym["l__GSINIT"] <= 0x4000 and sym["l__CODE_1"] <= 0x4000, "bank 0 or 1 is full"
print("free: bank 0 %d, bank 1 %d" % (0x4000 - sym["s__GSINIT"] - sym["l__GSINIT"], 0x4000 - sym["l__CODE_1"]))
m = re.search(r"([0-9A-F]{8})  l__LIT_7", p.with_suffix(".map").read_text(errors="replace"))
print("menus' bank: %d free" % (0x4000 - int(m[1], 16)))
assert int(m[1], 16) <= 0x4000, "the menus' bank is full"
# the interrupts
a = sym["_sms_irq"]
assert a < 0x4000 and d[0x38] == 0xC3 and d[sym["_INT_ISR"]:sym["_INT_ISR"] + 10] == bytes.fromhex("f5c5d5e5fde5dde5dbbf"), "GBDK's interrupt is another one"
d[0x39:0x3B] = bytes([a & 255, a >> 8])
# the colours' table (play.c sms_colours), and BG MODE B's bricks by the sky (start.c pal_take)
assert len(d) == 256 * 16384 and set(d[-16384:]) == {0xFF}, "the last bank is not free"
t = SC.table() + b"".join(struct.pack("<H", SC.word(SC.pattern((v & 3, v >> 2 & 3, v >> 4), 1)[k])) for k in (0, 1) for v in range(64))
d[-16384:-16384 + len(t)] = t
# the pause button's interrupt
a = sym["_sms_nmi"]
assert a < 0x4000
d[0x66:0x69] = bytes([0xC3, a & 255, a >> 8])
bank = {k: int(v) for k, v in re.findall(r"(gg_over_bank|gg_pcm_bank) = (\d+)", (ROOT / "gg/gen/lv_looks.c").read_text())}
# the pause menu's pictures: colours 2 (black) and 3 change places, 3 is the borders' black
o = bank["gg_over_bank"] * 16384
for r in range(o, o + 78 * 32, 4):
    p0, p1, p2, p3 = d[r:r + 4]
    d[r] = p0 ^ (p1 & ~p2 & ~p3 & 255)
# the recordings' fade tables (gg/tools/pcm.py) for its colour bytes
o = bank["gg_pcm_bank"] * 16384 + 0x400
for s in range(5):
    for v in range(256):
        d[o + s * 256 + v] = sum((((v >> k & 3) * s + 2) // 4) << k for k in (0, 2, 4))
d[0x7FFF] = 0x40 | d[0x7FFF] & 15            # the header's region: Master System, export
p.with_suffix(".sms").write_bytes(d)
p.with_suffix(".gg").unlink()
print(p.with_suffix(".sms"), len(d) >> 10, "KB")
