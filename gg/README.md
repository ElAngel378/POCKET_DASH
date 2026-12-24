# Game Gear version

All 21 levels complete: the game's real physics and objects, music, scrolling, animated tiles, colour triggers, the
mirrored view, percentage, ATTEMPT, death effect, coins, trail, fading objects, bricks and the level's end. Menus,
saves, pause, practice mode, NEW BEST, LEVEL COMPLETE, the sounds and the parallax: below.

    python gg/tools/songs.py            # songs -> gg/gen (needs fur2gb next to the repository; cached)
    python gg/tools/convert.py          # levels -> gg/gen/data.bin (5 s)
    python gg/tools/looks.py            # icons, players, sounds -> gg/gen/looks.bin (after convert.py)
    python gg/tools/build.py            # -> gg/build/POCKETDASH.gg  (the whole game)

Measuring (whole levels along their portals and pads, collision on, no death; prints drops and cycles):

    python gg/tools/build.py c0 -DDEBUG_GODMODE -DDEBUG_PROFILE      (--fast: quick compile, slower code)
    python gg/tools/route.py c0:clubstep:sheet.png c0:dryout ...
    python gg/tools/lines.py c0 clubstep ...                         (sprites a line, by kind)
    python gg/tools/mirror.py c0 LEVEL OUT.png FROM STEP COUNT       (a stretch frame by frame)

How it works: gg/src/play.c. Everything is converted to the VDP's formats at build time (one pool of data for all
levels, the same bytes stored once); each frame's uploads go out with the screen off between line 168 and line 24, the
lines a Game Gear never shows. Tile loads, map rows and map columns take turns.

Results (Mesen, 2026-12-22, everything of step 4 on): 2.8 MB with every level and song. 17 levels without a dropped
frame; Theory of Everything 7, Lightning Road 5, Electroman 3, Clutterfunk 1. The player's path and every spot that
kills are the GBC's in all 21 levels (same route on both, compared step by step). More than 8 sprites on a line: Clubstep 13 % of
frames, Lightning Road 17 %, Electroman 8 %; what the player uses is drawn first, so mostly decorations lose pieces.
(The first speed test's counts were wrong: the music interrupt hid some drops and doubled the sprite counts.)
Known difference: in Best Automatic Lvl's strobe the GBC starts its fades ~8 frames late, this version on time.
SDCC: gen.c internal errors in gg/src/end.c came from byte sums cast to int8_t in a big function; it is split up.

## The parallax (step 6)

- The pattern's lower half is its upper half moved, so 24 tiles (SKY_AT in convert.py) hold it. Per step only those that
  differ are sent (~14 of 24): lists in two banks (sky_banks), by step and place. sky_step in play.c, sent by a loop
  that takes the bytes off the stack pointer (575 cycles a tile).
- sky_fits: a step only if the longest of the last 6 frames (work + upload) still fits behind it. Otherwise the pattern goes
  with the level for a frame and on from there (catching up meant all 24 tiles, which fit even less: up to 35 skipped in a row). This rests on upload_lines being close to the real cost of an upload: guesses that
  are too high drop frames by themselves. SKY_SPARE = the margin in lines (32; 20 dropped more frames, 44 only skipped more).
- Results of 2026-12-22 (all spinning objects, the songs of music/GameGear): 38 dropped frames in 21 levels, 16 levels none;
  Clubstep 17, Electroman 8, Theory of Everything 6, Lightning Road 4, Clutterfunk 3 (a few more or less each run). Steps
  skipped: about 10 % in Theory of Everything, Electroman and Clubstep, 2 % in Clutterfunk, about 1 % or less elsewhere;
  objects turn 4 to 7 % slower than meant in the first three. SKY_SPARE 40: 13 fewer drops, 60 % more skips.
- route.py's DROP is now frames of the screen minus frames of the game. Before, it counted frames without an upload
  mark, which gave more (the 16 of the older result above were 10 to 14).
- After merging main: convert.py, looks.py, then a build. menusrc.py replaces text of the GBC's files and stops where it no longer finds it.

## The menus (step 5)

The GBC's menu files (src/state_*.c, stats, saves) run as they are; gg/tools/menusrc.py copies them into gg/gen/menu with
the few replacements they need, each with its ROM bank. gg/src/shim.c (bank 7, slot 2; its assembler that did not fit is in
gg/src/shim0.c, bank 0) is GBDK's drawing calls for the VDP: every pair (tile, palette) in use becomes a Game Gear tile.
Pause, NEW BEST: gg/src/over.c; the level's end and LEVEL COMPLETE: gg/src/finish.c; the chosen icons: gg/tools/looks.py;
the level complete sound as notes for the chip: gg/tools/sfx.py (compared up to 14 kHz: squares have sharp overtones).

The play and quit sounds are the recordings themselves (gg/tools/pcm.py, pcm_run in gg/src/shim0.c): 7866 samples a second,
one every two lines, by a loop counted in cycles with the interrupts off. The picture and the song stand still for those
0.8 s, but the fade to black runs in the same loop. pcm_play in play.c; in the menus a sound waits for the fade after it.

- The chip draws lines 0..191, also those the screen doesn't show: fast writes (16 cycles a byte) only on lines 192..261.
- The title: sky, ground and buttons have their own scroll (line interrupt in play.c). The buttons' tiles are sent for
  each sky position in two frames; what is late shows as an uneven sky, not as a missed frame: measure the sky's steps.
- The extra levels list moves the rows it has already and draws only the new one (LIST_STEP in menusrc.py).
- A level leaves the menus' song stopped: menu_run starts it again.
- Missed frames: title none (sky step late in about 2 of 100), list 4 a step down and 1 up, icon select 4 a move, help
  pages 7 to 8 a page; screens load in 15 to 43 frames of black.

## Music

The game plays the Furnace songs in `music/GameGear/` (Game Gear system, named like the Game Boy songs in
`music/Furnace/`). To change a song: edit its `.fur` in Furnace, save, then

    python gg/tools/songs.py && python gg/tools/convert.py && python gg/tools/looks.py && python gg/tools/build.py

`songs.py` has Furnace export each song (VGM: its sound chip writes) and packs that, one entry per frame; the
interrupt in `play.c` plays it. Keep a song's tempo and length: the level pulses follow the Game Boy song.
In songs over 60 ticks a second (Jumper, CantLetGo, hexagon force, Electroman Adventures) some ticks are not heard, as
the game updates the chip once a frame.

`python gg/tools/fur_direct.py` made these files from the Game Boy songs, channel by channel (its text says what
changes). It never overwrites a file that was edited (`--force NAME` does). `DryOut.fur` and `BaseAfterBase.fur` are arranged
by hand. A song without a file here is arranged by `gg_arrange.py`.
Two squares on the same note can cancel out: in the converted songs one of them is moved about 7 cents while both sound
(`apart` in `gg_arrange.py`). A file edited by hand plays exactly as it was saved.
