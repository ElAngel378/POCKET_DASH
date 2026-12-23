# Pocket Dash, Neo Geo

The Game Boy Color game on the Neo Geo: its own levels and its own physics code (`src/player.c`), with the picture at the console's
320 x 224 and Geometry Dash Advance's shades and songs, like the WonderSwan Color version (`ws/`), whose tools this one uses.

`bin/pocketdash.zip` is the cartridge, `bin/neogeo.xml` MAME's list with it. There are no menus yet: it starts with the first level and
goes on to the next after each. Every button jumps.

## Playing it (MAME)

No commercial BIOS is needed: ngdevkit's own (`share/ngdevkit/aes.zip`, `neogeo.zip`) does. Put the two zips next to
`pocketdash.zip` and `neogeo.xml`, then in that folder:

    mame aes -cart pocketdash -rompath . -hashpath . -skip_gameinfo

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
- `tools/play_ng.py 100,200 out.png`: pictures of frames
