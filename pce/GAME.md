# Pocket Dash for the PC Engine

    python pce/tools/build_game.py [level ...]        # pce/bin/POCKETDASH.pce, a 1 MB card (all levels that have a song)

Everything shown, heard and played comes from the Game Boy version in this repository: levels, collisions, objects,
physics, icons, menus, songs (`pce/music_smooth`, see MUSIC.md). The compiler and assembler are cc65's, with its small
C library (`CC65`, `LIB` in the build tools).

## Buttons

| | menus | level |
| --- | --- | --- |
| I or up | choose | jump, fly |
| II | back | practice: set a checkpoint |
| SELECT | | practice: take the last checkpoint away (or down) |
| RUN | choose | pause |

Practice mode is in the pause menu: it goes on from there with a checkpoint; back to NORMAL MODE starts the level again.
In practice mode checkpoints also come by themselves every 140 pixels (pause menu: AUTO POINTS).

## Where things are

| | |
| --- | --- |
| `src/engine.s` | picture, columns and rows, tiles that turn, sprites, interrupts; the start of the file explains one frame |
| `src/game.c` | player, objects, camera, checkpoints: the Game Boy's numbers |
| `src/effects.c` | percent, attempts, beat, crash, level end, pause |
| `src/menu.c`, `icon.c` | main menu, icons, level select |
| `src/save.c` | records and settings in the backup memory, entry POCKETDASH |
| `src/sfx.c`, `music.s` | sounds (channels 3 and 5), songs |
| `tools/level_art.py`, `level_pack.py` | what every 8 x 8 tile of a level means; a level's data |
| `tools/sprites.py`, `screens.py` | objects, player, icons; effects and menus |

## How the background shows through

A tile has four bit planes. Planes 0 and 1 hold the piece of moving background behind it, planes 2 and 3 the object
(nothing or 3 roles), so a colour is `role * 4 + background`. Each frame only planes 0 and 1 of the tiles in use are
rewritten. "Dark" has a darker colour for each background colour, so blocks are see-through.

An object tile at one place of the 8 x 6 tile background pattern is a **slot** (256). The console gives them out as
columns and rows come near the screen. There are not enough for crowded places, and each costs time every frame. There
`still_tiles` in level_pack.py gives the tiles that show the least background a still one, for areas of 16 x 16 tiles;
`SLOTS`, `CROWDED` and `EASY` set how many. More moving means more dropped frames: measure with check_route.py.
Share of the visible background that stands still: Clubstep 55 %, Electroman 23 %, Theory of Everything 8 %, others 0-2 %.

Tiles that turn come first in a level; pictures 2 and 3 follow after all tiles. `spin` puts the next picture into their
slots, some a frame.

The slots of one cell form a list. Those with a still background have 16 lists, by tile number: a single one was 100 long
in Clubstep and cost 109 dropped frames.

## Shades

The console has 8 steps a channel, so shades that are close on the Game Boy Color can round to the same colour and the
picture between them disappears. `darker()` in level_compile.py keeps the rounded colour if it is clearly darker than the
one above it (13 % of the brightness), else it takes the nearest in the same hue that is. `tools/shown.bin`: the 512
colours as Mesen shows them. A black sky stays black.

The ground (five shades, dithered, one tile row each) and the sprites (`shaded_*` in sprites.py) are shaded after Geometry
Dash Advance; orb and chain are its own art (`art/gda_*.png`, MIT licence in `art/GDA-LICENSE.txt`). Sprite colours 1-3 are
the Game Boy's, 4 white, 5-8 lighter and darker ones; palette 0 follows the icon's colours (`icon_paint`). Palette 15:
the turquoise mirror portal, so that both share their patterns. Thorns stay flat: a tile has room for 3 roles.

## Room (all of it is tight)

- Card: 1018 of 1024 KB; levels without turning tiles share sets of tiles (`share_tiles`). Sprite patterns: up to $7F00 of $8000 in VRAM (4 free). RAM: about 45 bytes free (menus keep variables in `activated`, menu.c `M()`), zero page 26. The C stack is at $2140 downwards, the processor's
  at $21FF downwards, `ROWBUF` at $2150-$219F between them.
- Bank at $E000 (always there): about 190 bytes. Game code at $8000: 1.3 KB; menus: 4.5 KB; page 6 (tables): 0.7 KB (the songs' tables are there too).
- 16 background palettes, one of them the ground's. 16 sprites on a line, the rest of a line is not drawn.
- ca65 takes a zero page variable used before its line for an absolute address, which is the video chip.
  build_game.py stops at that.
- cc65's `/ 2` rounds negative numbers down: `halve()`.

## Checks (Mesen without a window)

    python pce/tools/check_physics.py --seeds 1       # every level, frame by frame against the Game Boy ROM, random presses; every hit too
    python pce/tools/check_screen.py                  # pictures against the level's data, dropped frames, CPU
    python pce/tools/check_route.py clubstep          # dropped frames along the real route; random presses miss them
    python pce/tools/look.py clubstep 500 60          # a sheet of pictures
    python pce/tools/play.py 600 --at 60,400 --press 120-124:i

`PCE_BUILD=folder` lets them use a copy of a build (game.lbl, levels.txt, POCKETDASH.pce).
check_screen counts as wrong: broken bricks, colours in the middle of a change, and the top rows of the picture, which
can show the background a frame old in crowded places when the camera moves fast. What turns is not compared.

## Not there

- Fading blocks (Clubstep 66 cells, Electroman 2): shown solid. They need two more palettes than Clubstep has left.
- Statistics, credits, help, trail, random look, the "SIUMMM" voice, BG modes and cameras of the settings.
- Never tried on a real console. The layout of the backup memory agrees with Mesen's, not checked with other games.
