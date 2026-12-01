# Music in Pocket Dash

Pocket Dash plays Furnace songs through its own Game Boy driver, [fur2gb](https://github.com/Soteris24/fur2gb).

## Adding music

Run `build.bat` (`./build.sh` on Linux and macOS) after adding songs:

- **Furnace** (the game's music): put the `.fur` in `music/Furnace/`. Build once and it is in the `Song` list of every level in Tiled (Map > Map Properties), whatever the file is called; several levels can play the same song. `MenuLoop.fur` is the menu theme; a song no level picks is only in the music test. Songs must use a single Game Boy chip (DMG or CGB model); others are skipped with a warning.
Older songs made in hUGETracker (the `.uge` files in `music/Legacy/`) are no longer played by the game. To bring one back, convert it with fur2gb's `tools/uge2fur.py` (`python ../fur2gb/tools/uge2fur.py music/Legacy/Song.uge -o music/Furnace/Song.fur`), check it in Furnace and put it in `music/Furnace/`.

The Furnace songs are converted with [fur2gb](https://github.com/Soteris24/fur2gb), which plays each song in Furnace and checks the result write for write. On Windows you don't have to set anything up: the first time a song has changed, the build downloads fur2gb and its Furnace into `.tools`. If you develop fur2gb itself, a copy next to this repo (or `FUR2GB_DIR`) with its Furnace build is used instead. Finished songs are kept in `music/Furnace/converted/`, so only new or changed songs take time. On Linux and macOS the songs already in `src/furnace/` are kept.

## The driver: fur2gb

The game's music is written in [Furnace](https://github.com/tildearrow/furnace) and played by **[fur2gb](https://github.com/Soteris24/fur2gb)**, a Game Boy driver made for this project (also by Soteris24). It plays a Furnace song on the console exactly as Furnace plays it: the ROM makes the same register writes as Furnace's Game Boy chip, in the same order, tick by tick.

- **Converter:** `fur2gb.py` turns a `.fur` into C data. It runs the song in a patched Furnace, records every register write and checks that its own model of the player reproduces them, so a song that can't be played exactly is rejected or flagged instead of sounding slightly off.
- **Player:** a small Game Boy player (`furplayer`). The per-tick routine is in bank 0 and takes about 1.5-6k cycles per tick on average (up to about 12k on the busiest ticks), using about 260 bytes of RAM. Songs take 3-34 KB of ROM each.
- **Sound effects:** channels can be borrowed by sound effects and handed back, so the game's effects don't cut the song.
- **Verification:** `verify_rom.py` runs a test ROM headless in Mesen and compares every write with Furnace's, through the loop jumps.
- **hUGETracker songs:** `uge2fur.py` converts a hUGETracker module to a Furnace one that plays like hUGEDriver plays it.

Pocket Dash copies the driver into `src/furnace/` with `tools/convert_furnace.py` (see *Adding music* above). The driver, its tests and a full description are in the [fur2gb repository](https://github.com/Soteris24/fur2gb).

## Music credits

| Song | Made by |
|---|---|
| Menu theme (MenuLoop) | Sotos_24 |
| Stereo Madness | Ziqiangao |
| Back on Track | Sotos_24 |
| Polargeist | UserSniper |
| Dry Out | Sotos_24 |
| Base After Base | Sotos_24 |
| Can't Let Go | Sotos_24 |
| Jumper | Sotos_24 |
| Time Machine | NerdBoy628 |
| Cycles | NerdBoy628 |
| Xstep | Sotos_24 |
| Clutterfunk | Sotos_24 |
| ToE (Theory of Everything) | Sotos_24 |
| Electroman Adventures | ElAngel378 |
| Clubstep | Sotos_24 |
| Electrodynamix | Sotos_24 |
| Hexagon Force | NerdBoy628 |
| ToE 2 (Theory of Everything 2) | NerdBoy628 |
| Deadlocked | Ranedom |
| Ultimate Destruction | Sotos_24 |
| Stay Inside Me | Sotos_24 |
| Scheming Weasel | Ranedom |
