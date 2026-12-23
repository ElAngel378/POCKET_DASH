# Pocket Dash, Neo Geo

The Game Boy Color game on the Neo Geo: its own levels and its own physics code (`src/player.c`), with the picture at the console's
320 x 224 and Geometry Dash Advance's shades and songs, like the WonderSwan Color version (`ws/`), whose tools this one uses.

`bin/pocketdash.zip` is the cartridge, `bin/neogeo.xml` MAME's list with it. The menus are the Game Boy's, with everything they do:
levels, extra levels, icons and colours, settings, statistics, music room, credits, how to play.

| | menus | in a level |
|---|---|---|
| A | take | jump |
| B | back | jump; in practice mode: a checkpoint |
| up | | jump |
| C or D | the Game Boy's SELECT | practice mode: the last checkpoint away (down too) |
| Start | take | pause: menu, go on, restart, practice mode |

## Playing it (MAME)

No commercial BIOS is needed: ngdevkit's own (`share/ngdevkit/aes.zip`, `neogeo.zip`) does. Put the two zips next to
`pocketdash.zip` and `neogeo.xml`, then in that folder:

    mame aes -cart pocketdash -rompath . -hashpath . -skip_gameinfo

Progress is kept on a memory card. In MAME that is a file of 2048 zeros, made once (`python -c "open('card.neo','wb').write(bytes(2048))"`)
and given with `-memc card.neo`. The game writes to a blank card or its own only, never to one with other games' saves. Without a card
the progress lasts until the console is off.

(MAME says the BIOS has the wrong checksums: it is not SNK's.)

## Building

    python neogeo/tools/build.py            every level
    python neogeo/tools/build.py stereomadness

Needed: Python 3 with numpy and Pillow, and [ngdevkit](https://github.com/dciabrin/ngdevkit) (its MSYS2 packages, `ngdevkit` and
`ngdevkit-toolchain`), looked for in `C:/msys64/opt/ngdevkit/ucrt64` or `$NGDEVKIT`, with MSYS2's ucrt64 libraries beside it
(gmp, isl, mpc, mpfr, zstd, zlib). The compiler wants zlib as `libz-1.dll`; MSYS2 calls it `zlib1.dll`: a copy with that name in
ngdevkit's `bin` helps when the compiler fails without a word. MAME for the tests: `C:/msys64/opt/mame/mame.exe` or `$MAME`.

## How it works

- **The picture** has no background layers here, only sprites: columns of 16 x 16 tiles. The moving background is 22 of them, the level 22
  more; a column is written once, when it comes in at the right. Both exist twice, so that a new picture (a restart) is made unseen.
  Objects, player and text are in two lots of 146 sprites that take turns.
- **Tiles**: all in the sprite ROM, nothing is loaded while playing. `tools/convert.py` makes them from the WonderSwan converter's cells,
  packs their colours into a few palettes for all levels, and writes the levels as data for the 68000.
- **Colours** are the Game Boy Color's 15 bits. The level's colour steps are worked out by the converter; `pal_take` makes the palettes from them.
- **The menus** are the Game Boy's own files (`tools/menusrc.py` adapts them as the WonderSwan version does). `src/gbc.c` stands in for the
  Game Boy's screen: its maps and sprites become strips of 8 x 8 tiles (16 x 16 in the ROM, shown at half size). A tile is found by its
  bytes in a table; the ones the game makes while it runs (letters, bars, coloured icons) are collected by `tools/menus.py` into
  `art/menu_tiles.bin`, and are in the ROM from the next build on. After a change to a menu: walk through it with that script and build again.
- **Over a level** (pause, practice, NEW BEST, LEVEL COMPLETE): `src/over.c`. Saves: `src/card.c`.
- **The physics** are `src/player.c` and the object and camera code of `src/sp_draw.c` and `src/gameplay.c`, taken by `ws/tools/shared.py`.
  `tools/shared.py` only turns round the bytes of its 16 bit numbers (the 68000 has the high one first). `-mshort`: int has 16 bits, as on the Game Boy.
- **The view** shows 40 lines above and 40 below the Game Boy's 144. At the end wall it stands and the player goes on towards the wall.
- **Mirror portals**: the level closes like a curtain in 14 frames, the mirrored columns are written behind it (6 a frame) in the set not
  shown, then the colours come back in 8. The curtain leaves out sprites; the percentage stays.
- **Program ROM**: code and level data in the first MB, the levels' columns (`cols__bank.s`) in the second.
- **Songs** are one long recording each (ADPCM-B, 20 kHz), made by `tools/music.py` from the modules in `ws/music`, slower by the 0.9 % that a
  second has fewer frames here (59.19). The recordings and the crash use ADPCM-A.

## Tests (all in MAME, without a window)

- `tools/compare.py [level]`: position, speed, gravity, mode and picture on every frame, against the GBC game in Mesen (needs `bin/POCKETDASH.gb` with its `.noi`)
- `tools/speed.py [level]`: frames shown twice, and how much of a frame the longest one takes
- `tools/check_sound.py [level]`: is the song in time with the level
- `tools/menus.py "250 a 90 right*3" 300,400 out.png`: presses buttons in the menus (numbers are frames to wait), pictures
- `tools/play_ng.py 100,200 out.png`: pictures of frames
