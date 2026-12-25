#!/usr/bin/env python3
"""Can the section be beaten? Runs the ROM's own game code and searches for the jumps."""
import build_game
from tia_view import View


def main():
    rom, lab = build_game.main()
    m = View(rom)
    m.frame(), m.frame()
    at = lambda n: lab[n] - 0x80
    stop = 0xF0F0                                        # a return address nothing uses

    def frame(state, press):
        ram, m.sc[:] = state[0], state[1]
        m.ram[:] = ram
        m.s, m.pc, m.fire = 0xF7, lab["update"], press
        m.ram[0x78], m.ram[0x79] = stop - 1 & 255, stop - 1 >> 8
        while m.pc != stop:
            m.step()
        m.log.clear()
        return bytes(m.ram), bytes(m.sc)

    m.bank = 1
    start = bytes(m.ram), bytes(m.sc)
    seen, best = set(), 0
    todo = [(start, ())]
    while todo:
        s, jumps = todo.pop()
        while True:
            r = s[0]
            x = r[at("pos")] | r[at("posh")] << 8
            if r[at("dead")]:
                best = max(best, x)
                break
            if x // 16 >= build_game.LAST - 3:
                print(f"passable, {len(jumps)} jumps, at x = {jumps}")
                return jumps
            on_ground = r[at("ground")]
            key = x, r[at("cy")], r[at("vyl")], r[at("vyh")]
            if key in seen:
                break
            seen.add(key)
            if on_ground or len(jumps) == 0 and x < 8:
                todo.append((frame(s, True), jumps + (x,)))
            s = frame(s, False)
    print("NOT passable: furthest x", best, "column", best // 16 + 3)


if __name__ == "__main__":
    main()
