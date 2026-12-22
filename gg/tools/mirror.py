#!/usr/bin/env python3
"""Pictures of a level at given camera positions (every screen from FROM on, STEP frames apart), steered like route.py.
Usage: python gg/tools/mirror.py ROM level OUT.png FROM STEP COUNT"""
import io, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import route as R
from PIL import Image
rom, level, out, a, step, n = sys.argv[1], sys.argv[2], sys.argv[3], *map(int, sys.argv[4:7])
R.LUA = R.LUA.replace("if SH[si] and x>=SH[si] then si=si+1", "if x>=%d and si<=%d then snf=(snf or 0)+1 end if x>=%d and si<=%d and snf%%%%%d==0 then si=si+1" % (a, n, a, n, step)).replace(
    "if x<px or frames>7000 then", "if x<px or frames>7000 or si>%d then" % n)
pics = [bytes.fromhex(l.split(" ", 2)[2]) for l in R.run(rom, level, [1]) if l.startswith("P ")]
s = Image.new("RGB", (6 * 162, -(-len(pics) // 6) * 146), (255, 0, 255))
for i, p in enumerate(pics):
    s.paste(Image.open(io.BytesIO(p)).convert("RGB"), (i % 6 * 162, i // 6 * 146))
s.save(out)
print(len(pics))
