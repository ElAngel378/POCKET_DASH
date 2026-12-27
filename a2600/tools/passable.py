#!/usr/bin/env python3
"""A way through each whole level: found with gb_rules.py, then played by the ROM itself, picture, music and all.
Every frame has to have 262 lines, the player has to arrive, the music has to be the song.

    python a2600/tools/passable.py [level 0, 1]"""
import sys

import build_game
import gb_rules
import tia_song
from tia_view import View, start


def search(high=False):
    """the frames with the button held; high: Stereo Madness's last ship part on its upper way"""
    p = gb_rules.Player(build_game.collision(), sorted(gb_rules.things()), gb_rules.ATARI)
    keep = "x y v flipped ship last buffered ground dead".split()
    end = (build_game.COLS - 10) * 16
    xs = [build_game.CUBEX + (711 * n >> 8) for n in range(6000)]
    seen, best = set(), 0
    root = (tuple(getattr(p, k) for k in keep), frozenset())
    todo = [(root, 1, None, False)]                      # state, frame, (way, frame of change), button
    while todo:
        (state, used), n, way, fire = todo.pop()
        for k, v in zip(keep, state):
            setattr(p, k, v)
        p.used = set(used)
        hold = 0
        while True:
            p.x = xs[n]
            if p.x >= end:
                out, w, last = [], way, n
                while w:
                    w, at, was = w
                    if was:
                        out += range(at, last)
                    last = at
                return sorted(out), p
            key = n, p.y >> 9, p.v >> 5, p.flipped, p.ship, p.last, p.buffered, fire, len(p.used)
            if key in seen:
                break
            seen.add(key)
            # the other choice, for later: the cube on the ground or by an orb; the ship every few frames
            orb = any(what == "orb" and -20 < ox - p.x < 24 for ox, _, what in p.things)
            if p.ship and n % 6 == 0 or not p.ship and (p.ground or orb or p.last):
                st = tuple(getattr(p, k) for k in keep), frozenset(p.used)
                todo.append((st, n, (way, n, not fire), not fire))
            p.step(fire)
            if p.dead or high and p.x > 800 * 16 and p.y > 104 << 8:
                if p.x > best:
                    best = p.x
                break
            n += 1
    print("NOT passable: furthest column", best // 16)
    return None


def play(rom, lab, held, level, icon=0):
    """the ROM, frame by frame: lines per frame, the time left in both halves, the music"""
    held = set(held)
    m = View(rom)
    start(m, level, icon)
    g = lambda n: m.ram[lab[n] - 128]
    read, left, asked = m.rd, {}, [None]

    def rd(a):                                           # the first look at the timer: what was left
        if a == 0x284:
            if asked[0] != m.t_at:
                asked[0] = m.t_at
                left[m.t_val] = min(left.get(m.t_val, 9999), (m.t_val - 1) * 64 - (m.cyc - m.t_at))
        return read(a)
    m.rd = rd
    n, sound, now, lines = 0, [], bytearray(6), set()
    while g("over") < 2 and not g("dead"):
        m.fire = n + 1 in held
        x = g("pos")
        for _, a, v in m.frame():
            if 0x15 <= a <= 0x1A:
                now[a - 0x15] = v
        sound.append(tuple(now))
        n += g("pos") != x
        if n > 3:
            lines.add(m.frames[-1] - m.frames[-2])
    print(f"the ROM, icon {icon}: {n} frames, {'arrives' if g('over') else 'CRASHES'}, lines per frame {lines}, least time left {left}")
    song = [(a[0], b[0], a[1], b[1], a[2], b[2]) for a, b in zip(*tia_song.frames(build_game.A / "music" / f"{build_game.L['song']}.fur"))]
    heard = lambda t: tuple(v if i > 3 or t[4 + i % 2] else 0 for i, v in enumerate(t))

    def differ(o):
        """now and then it waits a frame (build_game.hold)"""
        wrong = waits = 0
        for i, s in enumerate(sound[o:n]):
            j = i - waits
            if j >= len(song):
                break
            if heard(s) != heard(song[j]):
                if j and heard(s) == heard(song[j - 1]):
                    waits += 1
                else:
                    wrong += 1
        return wrong, waits
    wrong, waits = min(differ(o) for o in range(6))
    every = 2 * build_game.hold()
    print(f"music: {wrong} of {n} frames differ from the song, {waits} waits (every {every} frames)")
    wrong = wrong or abs(waits - (n / every if every else 0)) > 1.5
    return bool(g("over")) and lines == {262} and not wrong


def main():
    rom, labs = build_game.main()
    ok = True
    for i in map(int, sys.argv[1:] or range(len(labs))):
        build_game.use(i)
        held, p = search()
        print(f"{build_game.L['key']}, a way: {len(held)} frames with the button down, {len(p.used)} things touched")
        (build_game.B / "way.txt").write_text(repr(held))
        for icon in (0, 3):                              # (a face takes the most time)
            ok &= play(rom, labs[i], held, i, icon)
    return not ok


if __name__ == "__main__":
    raise SystemExit(main())
