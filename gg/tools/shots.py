#!/usr/bin/env python3
"""Screenshots of a ROM in Mesen, headless, as one sheet.
Usage: python gg/tools/shots.py ROM OUT.png COLUMNS SCALE frame [frame ...]"""
import io, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image
MESEN = r'C:\Users\soter\OneDrive\Documents\Mesen.exe'
LUA = '''local want = { %s }
local f, k = 0, 1
emu.addEventCallback(function()
  f = f + 1
  if f == want[k] then
    local png = emu.takeScreenshot()
    print("SHOT " .. f .. " " .. (png:gsub(".", function(c) return string.format("%%02x", c:byte()) end)))
    k = k + 1
    if not want[k] then emu.stop(0) end
  end
end, emu.eventType.endFrame)
'''


def shots(rom, frames):
    with tempfile.TemporaryDirectory() as t:
        s = Path(t) / "s.lua"
        s.write_text(LUA % ", ".join(map(str, sorted(frames))))
        r = subprocess.run([MESEN, '--testrunner', str(Path(rom).resolve()), str(s)], capture_output=True, text=True, timeout=300)
    out = {}
    for line in r.stdout.splitlines():
        if line.startswith('SHOT '):
            _, f, hx = line.split(' ', 2)
            out[int(f)] = Image.open(io.BytesIO(bytes.fromhex(hx))).convert('RGB')
    return out


if __name__ == '__main__':
    rom, dst, cols, scale = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    im = shots(rom, [int(x) for x in sys.argv[5:]])
    L = [im[f] for f in sorted(im)]
    w, h = L[0].size
    sheet = Image.new('RGB', (cols * (w + 2) * scale, -(-len(L) // cols) * (h + 2) * scale), (255, 0, 255))
    for i, m in enumerate(L):
        sheet.paste(m.resize((w * scale, h * scale), 0), (i % cols * (w + 2) * scale, i // cols * (h + 2) * scale))
    sheet.save(dst)
    print(len(L), "shots", (w, h))
