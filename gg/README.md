# Game Gear version: speed test (step 1)

Two levels (Clubstep, Electroman Adventures) with the game's real physics and objects, music, scrolling, animated
tiles and colour triggers. No menus, saves, HUD, trail, fading blocks, mirrored view, coin pickup, bricks or parallax.

    python gg/tools/songs.py            # songs -> gg/gen (needs ../fur2gb; ~100 s the first time, then cached)
    python gg/tools/convert.py          # levels -> gg/gen
    python gg/tools/build.py speedtest  # -> gg/build/speedtest.gg  (buttons 1, 2: jump, START: the other level)

Measuring (whole level along its portals and pads, collision on, no death; prints drops and cycles):

    python gg/tools/build.py c0 -DDEBUG_GODMODE -DDEBUG_PROFILE
    python gg/tools/build.py c1 -DDEBUG_GODMODE -DDEBUG_PROFILE -DSTART_LEVEL=1
    python gg/tools/route.py c0:clubstep:sheet0.png c1:electromanadventures:sheet1.png

How it works: gg/src/play.c. Everything is converted to the VDP's formats at build time; each frame's uploads go out
with the screen off between line 168 and line 24, the lines a Game Gear never shows.

Results (Mesen, 2026-12-22): 0 dropped frames of 5093 and of 4978. Frames with more than 8 sprites on a line (the
Game Gear's limit): 42 % and 21 %.
