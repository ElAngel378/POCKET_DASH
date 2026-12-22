#!/usr/bin/env python3
"""Drive a playable ROM's menus: run(keys, shots) -> {frame: picture}, printed lines.
keys: [(from, to, 'one' | 'two' | 'start' | 'up' ...)]. Shows the colours that found no place (sh_over)."""
import io, re, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import route as R
from PIL import Image
ROOT = Path(__file__).resolve().parents[2]


def run(keys, shots, rom="POCKETDASH", lua="", sram=None):
    noi = (ROOT / "gg/build" / (rom + ".noi")).read_text()
    sym = {m[1]: int(m[2], 16) & 0xFFFF for m in re.finditer(r"DEF _(\w+) 0x([0-9A-Fa-f]+)", noi)}
    with tempfile.TemporaryDirectory() as t:
        (Path(t) / "n.sms").write_bytes((ROOT / "gg/build" / (rom + ".sms")).read_bytes())
        (Path(t) / "n.lua").write_text("""local M=emu.memType.smsMemory local f=0 local S={} for _,v in ipairs({%s}) do S[v]=true end
local K={%s} local function rd(a) return emu.read(a,M) end local function w16(a) return rd(a)+256*rd(a+1) end
%s
emu.addEventCallback(function() local i={} for _,k in ipairs(K) do if f>=k[1] and f<=k[2] then i[k[3]]=true end end emu.setInput(i,0) end, emu.eventType.inputPolled)
emu.addEventCallback(function() f=f+1 if S[f] then local s=emu.takeScreenshot() print("P "..f.." "..rd(%d).." "..(s:gsub('.',function(c) return string.format('%%02x',c:byte()) end))) end if f>%d then emu.stop(0) end end, emu.eventType.endFrame)
""" % (",".join(map(str, shots)), ",".join("{%d,%d,'%s'}" % (a, b, "pause" if k == "start" else k) for a, b, k in keys), re.sub(r"\$(\w+)", lambda m: str(sym[m[1]]), lua), sym["sh_over"], max(shots)))
        o = subprocess.run([R.MESEN, "--testrunner", str(Path(t) / "n.sms"), str(Path(t) / "n.lua")], capture_output=True, text=True, timeout=200).stdout.splitlines()
    im, rest = {}, []
    for l in dict.fromkeys(o):
        if l.startswith("P "):
            _, f, x, h = l.split(" ", 3)
            im[int(f)] = (int(x), Image.open(io.BytesIO(bytes.fromhex(h))).convert("RGB"))
        else:
            rest.append(l[:300])
    return im, rest


def sheet(ims, cols, dst, k=2):
    w, h = ims[0].size
    s = Image.new("RGB", (cols * (w + 2) * k, -(-len(ims) // cols) * (h + 2) * k), (255, 0, 255))
    for i, m in enumerate(ims):
        s.paste(m.resize((w * k, h * k), 0), (i % cols * (w + 2) * k, i // cols * (h + 2) * k))
    s.save(dst)
