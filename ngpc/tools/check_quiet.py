#!/usr/bin/env python3
"""Nothing sounds any more once the music was stopped, wherever that can be. Usage: python ngpc/tools/check_quiet.py"""
import numpy as np

from emu import A, B, DOWN, LEFT, START, Emu
from finish import press
from menus import menus


def quiet(what, e, wait=150):
    def run(n):
        for _ in range(n):
            e.set("debug_mode", 1)      # (no crash: the next attempt has music again)
            e.run()
    run(wait)                           # (a recording may still play)
    e.m.audio()
    run(120)
    a = e.m.apu_state()
    v = [*a.square_vol_left, a.noise_vol_left, *a.square_vol_right, a.noise_vol_right]
    x = np.frombuffer(e.m.audio(), np.int16)
    print("%-34s mus_on %d, volumes %s, swing %d %s" % (what, e.r("mus_on"), v, int(x.max()) - int(x.min()), "" if not any(v) else "STILL SOUNDS"))


def song_ends(e):
    """as at the end of a song that does not loop"""
    e.set("mus_on", 0)


def main():
    for t in (0, 7, 13, 29):            # (at different notes)
        e = Emu(); menus("300 down a 200", e=e); e.run(t); press(e, DOWN); press(e, A); quiet("settings, music off", e)
        press(e, B, 200); quiet("the title with music off", e)
        e = Emu(); menus("300 down left a 200 a 200", e=e); e.run(t); press(e, A); quiet("music room, stopped", e)
        press(e, A, 100); press(e, B); e.run(3); print("  back at the title: mus_on", e.r("mus_on"))
        e = Emu().enter(0); e.run(400 + t); press(e, START); quiet("pause", e)
        e = Emu().enter(0); e.run(400 + t); song_ends(e); quiet("a song that ended", e, 5)


if __name__ == "__main__":
    main()
