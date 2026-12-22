#!/usr/bin/env python3
"""The speed test levels' songs as SN76489 streams (gg_from_gb.py): gg/gen/mu_*"""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import gg_songs as S
OUT = S.REPO / "gg" / "gen"

def main():
    names = sys.argv[1:] or ["clubstep", "electromanadventures"]
    furs = {S.song_ident(f.stem): f for f in (S.REPO / "music" / "Furnace").glob("*.fur")}
    ends = dict(S.game_songs())
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("mu_*"): f.unlink()
    bank, rows = 56, []
    for i, n in enumerate(names):
        frames, loop = S.stream(furs[n], once=ends[n] != 0, force=False)
        data = [bytearray()]
        start = bank
        lp = None
        for f, ch in enumerate(frames):
            if len(data[-1]) + len(ch) + 2 > 16384:
                data[-1].append(0x7F); data.append(bytearray())
            if f == loop: lp = (len(data) - 1, len(data[-1]))
            data[-1] += ch
        data[-1].append(0x7E)
        for k, d in enumerate(data):
            fn = "mu_%d_%d" % (i, k)
            (OUT / (fn + ".bin")).write_bytes(bytes(d))
            (OUT / (fn + ".c")).write_text('#pragma bank %d\n#include <gbdk/platform.h>\n#include <gbdk/incbin.h>\nINCBIN(%s, "gg/gen/%s.bin")\n' % (bank, fn, fn))
            bank += 1
        rows.append("    { %d, %d, 0x%04X }," % (start, start + lp[0] if lp else 0, 0x8000 + lp[1] if lp else 0))
        print(n, len(frames), "frames, loop", loop, sum(map(len, data)), "bytes, longest", max(map(len, frames)))
    (OUT / "mu_index.c").write_text('#include "gglevel.h"\nconst GgSong gg_songs[] = {\n' + "\n".join(rows) + "\n};\n")
main()
