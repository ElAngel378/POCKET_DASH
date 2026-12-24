#!/usr/bin/env python3
"""Play the game in a window (NgpCraft's emulator core; needs pygame). Arrows, Z or space: A, X: B, Enter: Option (pause), Escape: quit.
Usage: python ngpc/tools/play.py [level]      (a name as in levels/level_data: straight into it)
The save: ngpc/build/play.sav"""
import os
import sys
import time

import numpy as np
import pygame

from emu import A, B, DOWN, LEFT, NG, RIGHT, START, UP, Emu

KEYS = {pygame.K_UP: UP, pygame.K_DOWN: DOWN, pygame.K_LEFT: LEFT, pygame.K_RIGHT: RIGHT, pygame.K_z: A, pygame.K_SPACE: A, pygame.K_x: B,
        pygame.K_RETURN: START}
ZOOM = 4
FRAME = 1 / 59.95
PART = 1024 * 4                          # bytes of sound at a time
TEST = float(os.environ.get("PLAY_TEST", 0))   # seconds, then it says how fast it was
SAVE = NG / "build" / "play.sav"


def main():
    e = Emu()
    if SAVE.exists():
        e.m.flash_restore(0x3F8000, SAVE.read_bytes())
    if sys.argv[1:]:
        e.enter(sys.argv[1])
    pygame.display.init()
    win = pygame.display.set_mode((160 * ZOOM, 152 * ZOOM))
    pygame.display.set_caption("Pocket Dash, Neo Geo Pocket Color")
    # always stereo, whatever the PC's output is (SDL converts). The clock sets the pace; the sound goes out in whole parts, without gaps
    try:
        pygame.mixer.init(44100, -16, 2, 512, allowedchanges=0)
        ch = pygame.mixer.Channel(0)
    except pygame.error as x:
        ch = None
        print("no sound:", x)
    pcm = bytearray()
    due, frames, start = time.perf_counter(), 0, time.perf_counter()
    while True:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                SAVE.write_bytes(e.m.flash_peek(0x3F8000, 0x4000))
                return
        if ch and len(pcm) >= PART and not ch.get_queue():
            ch.queue(pygame.mixer.Sound(buffer=bytes(pcm[:PART])))
            del pcm[:PART]
        now = time.perf_counter()
        if now < due:
            time.sleep(min(due - now, 0.001))
            continue
        due = max(due + FRAME, now - 3 * FRAME)         # (after a hitch: not everything at once)
        down = pygame.key.get_pressed()
        keys = 0
        for k, v in KEYS.items():
            if down[k]:
                keys |= v
        e.run(1, keys)
        a = e.m.audio()
        if len(pcm) < 44100 * 4 // 10:                  # (at most a tenth of a second late)
            pcm.extend(a)
        f = np.array(e.m.framebuffer(), np.uint16).reshape(152, 160).T
        s = pygame.surfarray.make_surface(np.stack([(f >> k & 15) * 17 for k in (0, 4, 8)], 2).astype(np.uint8))
        win.blit(pygame.transform.scale(s, win.get_size()), (0, 0))
        pygame.display.flip()
        frames += 1
        if TEST and now - start > TEST:
            print(pygame.mixer.get_init(), "%.1f frames a second, sound waiting: %d ms" % (frames / (now - start), len(pcm) / 176.4))
            return


if __name__ == "__main__":
    main()
