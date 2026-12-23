#!/usr/bin/env python3
"""The same level on the GBC (in Mesen) and here (NgpCraft's emulator core), the same buttons at the same places, no death: where the player
is, how fast, its gravity, mode and picture on every frame of the level, and where it would have died. Also counts the frames shown twice.
The GBC ROM: bin/POCKETDASH.gb with its .noi, from tools/build.py in this folder; its run is kept in ngpc/build.
Usage: python ngpc/tools/compare.py [levels, else all]"""
import hashlib
import importlib.util
import sys
from concurrent.futures import ProcessPoolExecutor

from emu import A, NG, Emu

sys.path.append(str(NG.parent / "ws" / "tools"))


def gbc_tools():
    s = importlib.util.spec_from_file_location("compare_ws", NG.parent / "ws" / "tools" / "compare.py")
    G = importlib.util.module_from_spec(s)
    s.loader.exec_module(G)
    G.LOG = G.LOG.replace('r(P+12)) end', 'r(P+12) .. " " .. w(P+24)) end')
    return G


def level_names():
    import re
    return re.findall(r"// (\w+)$", (NG / "gen" / "levels.c").read_text().split("\n};")[0], re.M)


def here(name, n):
    """the lines of LOG for this console, and the frames shown twice"""
    e = Emu()
    e.set("level_pick", level_names().index(name))
    P, pc = e.sym["player"], e.sym["player_update"]
    out, st, on, top, last = [], 0, False, 0, 0
    jp = e.sym["joypad"]
    e.m.set_breakpoints([pc, jp])
    e.m.set_write_log(P + 7, P + 7)
    for f in range(n + 200):
        s = e.run()
        while s.stop_status == BREAKPOINT:
            if on and any(r.value == 1 and r.addr == P + 7 for r in e.m.write_log(8)):      # (since the last frame)
                out.append("H " + next(v for v in reversed(out) if v[0] == "L").split()[1])
            e.m.set_write_log(P + 7, P + 7)
            if s.stop_pc == jp:         # the button, as the game looks at it
                x = e.w("cam_px")
                e.keys = A if on and (x % 150 < 40 or x % 370 < 9) else 0
                e.m.write(0x6F82, bytes([e.keys]))
            else:
                on = True
                e.set("debug_mode", 1)
                b = e.m.read(P, 28)
                w = lambda i: b[i] | b[i + 1] << 8
                out.append("L %d %d %d %d %d %d %d %d" % (w(0), w(2), w(4), b[8], b[9], b[11], b[12], w(24)))
            e.m.run(1, record=False)    # over the breakpoint
            s = e.m.run_frames(1)
        if f < 5:                       # (the RAM is cleared at first)
            e.set("level_pick", level_names().index(name))
        x = e.w("cam_px") if on else 0
        top = max(top, x)
        if on and e.r("end_st") and not st:
            st = 1
            out.append("E %d" % e.w("drops"))
        if top > 3000 and x < 100:
            out.append("D %d" % e.w("drops"))
            break
    return out


BREAKPOINT = 40


def one(name, n=9000):
    f = NG / "build" / ("gbc_%s.txt" % name)
    G = gbc_tools()
    key = "%s %d" % (hashlib.sha256(G.GB.read_bytes() + G.LOG.encode()).hexdigest(), n)
    a = f.read_text().splitlines() if f.exists() else [""]
    if a[0] != key:
        a = [key] + [x for x in G.gbc(name, n) if x[:2] in ("L ", "H ")]
        f.write_text("\n".join(a))
    b = here(name, n)

    def level(out):                 # the first run through the level: by the player's x
        st, hits, px = [], [], -1
        for l in out:
            if l[:2] == "L ":
                v = tuple(map(int, l[2:].split()))
                if v[0] < px:
                    break
                if v[0] != px:
                    st.append(v)
                px = v[0]
            elif l[:2] == "H ":
                hits.append(int(l[2:]))
        return st, sorted(set(hits))
    (sa, ha), (sb, hb) = level(a), level(b)
    if not sa or not sb:
        return "%-20s a run without a level: GBC %s, here %s" % (name, a[:4], b[:4])
    n = min(len(sa), len(sb))
    diff = [i for i in range(n) if sa[i] != sb[i]]
    end = min(sa[n - 1][0], sb[n - 1][0])
    ha, hb = [h for h in ha if h <= end], [h for h in hb if h <= end]
    drops = [x for x in b if x[:2] in ("E ", "D ")]
    t = "%-20s frames: GBC %d, here %d (to x %d, %d), different: %d; would have died: GBC %d, here %d%s; dropped frames: %s" % (
        name, len(sa), len(sb), sa[-1][0], sb[-1][0], len(diff), len(ha), len(hb),
        "" if ha == hb else ", only GBC %s, only here %s" % (sorted(set(ha) - set(hb))[:6], sorted(set(hb) - set(ha))[:6]), drops)
    for i in diff[:3]:
        t += "\n  frame %d: x, y, speed, gravity, mode, picture, its timer, window: GBC %s, here %s" % (i, sa[i], sb[i])
    return t


def main():
    names = [n for n in level_names() if not sys.argv[1:] or n in sys.argv[1:]]
    with ProcessPoolExecutor(5) as ex:
        for t in ex.map(one, names):
            print(t, flush=True)


if __name__ == "__main__":
    main()
