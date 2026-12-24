#!/usr/bin/env python3
"""Play the game in a window (NgpCraft's emulator core; needs pygame). Arrows, Z or space: A, X: B, Enter: Option (pause), Escape: quit.
Usage: python ngpc/tools/play.py [level]      (a name as in levels/level_data: straight into it)
The save: ngpc/build/play.sav"""
import sys

import numpy as np
import pygame

from emu import A, B, DOWN, LEFT, NG, RIGHT, START, UP, Emu

KEYS = {pygame.K_UP: UP, pygame.K_DOWN: DOWN, pygame.K_LEFT: LEFT, pygame.K_RIGHT: RIGHT, pygame.K_z: A, pygame.K_SPACE: A, pygame.K_x: B,
        pygame.K_RETURN: START}
ZOOM = 4
SAVE = NG / "build" / "play.sav"


def main():
    e = Emu()
    if SAVE.exists():
        e.m.flash_restore(0x3F8000, SAVE.read_bytes())
    if sys.argv[1:]:
        e.enter(sys.argv[1])
    pygame.mixer.init(44100, -16, 2, 512)
    pygame.init()
    win = pygame.display.set_mode((160 * ZOOM, 152 * ZOOM))
    pygame.display.set_caption("Pocket Dash, Neo Geo Pocket Color")
    ch = pygame.mixer.Channel(0)
    while True:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                SAVE.write_bytes(e.m.flash_peek(0x3F8000, 0x4000))
                return
        if ch.get_queue():              # (the sound sets the pace)
            pygame.time.wait(1)
            continue
        down = pygame.key.get_pressed()
        keys, pcm = 0, b""
        for k, v in KEYS.items():
            if down[k]:
                keys |= v
        for _ in range(2):
            e.run(1, keys)
            pcm += e.m.audio()
            f = np.array(e.m.framebuffer(), np.uint16).reshape(152, 160).T
            s = pygame.surfarray.make_surface(np.stack([(f >> k & 15) * 17 for k in (0, 4, 8)], 2).astype(np.uint8))
            win.blit(pygame.transform.scale(s, win.get_size()), (0, 0))
            pygame.display.flip()
            pygame.time.wait(6)
        ch.queue(pygame.mixer.Sound(buffer=pcm))


if __name__ == "__main__":
    main()
