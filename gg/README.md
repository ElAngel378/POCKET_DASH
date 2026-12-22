# Game Gear version: the levels (steps 2 to 4)

All 21 levels complete: the game's real physics and objects, music, scrolling, animated tiles, colour triggers, the
mirrored view, percentage, ATTEMPT, death effect, coins, trail, fading objects, bricks and the level's end. No menus,
saves, pause, practice mode, NEW BEST, LEVEL COMPLETE screen or its sound yet; no parallax.

    python gg/tools/songs.py            # songs -> gg/gen (needs fur2gb next to the repository; cached)
    python gg/tools/convert.py          # levels -> gg/gen/data.bin (5 s)
    python gg/tools/build.py native     # -> gg/build/native.gg  (1, 2: jump; START, right / left: next / previous level)

Measuring (whole levels along their portals and pads, collision on, no death; prints drops and cycles):

    python gg/tools/build.py c0 -DDEBUG_GODMODE -DDEBUG_PROFILE      (--fast: quick compile, slower code)
    python gg/tools/route.py c0:clubstep:sheet.png c0:dryout ...
    python gg/tools/lines.py c0 clubstep ...                         (sprites a line, by kind)
    python gg/tools/mirror.py c0 LEVEL OUT.png FROM STEP COUNT       (a stretch frame by frame)

How it works: gg/src/play.c. Everything is converted to the VDP's formats at build time (one pool of data for all
levels, the same bytes stored once); each frame's uploads go out with the screen off between line 168 and line 24, the
lines a Game Gear never shows. Tile loads, map rows and map columns take turns.

Results (Mesen, 2026-12-22, everything of step 4 on): 2.8 MB with every level and song. 17 levels without a dropped
frame; Theory of Everything 7, Electroman 4, Lightning Road 3, Clutterfunk 1. The player's path and every spot that
kills are the GBC's in all 21 levels (same route on both, compared step by step). More than 8 sprites on a line: Clubstep 13 % of
frames, Lightning Road 17 %, Electroman 8 %; what the player uses is drawn first, so mostly decorations lose pieces.
(The first speed test's counts were wrong: the music interrupt hid some drops and doubled the sprite counts.)
Known difference: in Best Automatic Lvl's strobe the GBC starts its fades ~8 frames late, this version on time.
SDCC: gen.c internal errors in gg/src/end.c came from byte sums cast to int8_t in a big function; it is split up.

## Music
`gg_arrange.py` arranges each Game Boy song for the Game Gear's chip by itself (its rules: the text at its top);
`gg_song_settings.json` can change a rule's numbers for one song. A song arranged by hand goes in
`music/GameGear/` under the Game Boy song's file name (Furnace, Game Gear system) and is used as it is: Dry Out.
`python gg/tools/gg_psg.py [song]` compares the result with the Game Boy song in numbers (loudness per band in dB,
distance, drum onsets, bass envelope).

Order for each song: a hand-made one (`music/GameGear/`), then Famidash's NES version (`music/GameGear/nes/`, made by
`gg_nes_extract.py` from its FamiStudio project; `gg_nes.py` turns it into voices), then the Game Boy one. `{"song id":
{"source": "gb"}}` in `gg_song_settings.json` picks the Game Boy one. The level pulses follow the version that plays
(`gg/gen/mu_beats.json`).
