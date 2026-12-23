# Pocket Dash for the WonderSwan Color

`ws/bin/POCKETDASH.wsc`. The whole game: menus, 21 levels, practice mode, saves.
A, B or up: jump. Start: pause. The other four direction buttons (Y): SELECT. Practice: B sets a checkpoint, down or SELECT removes it.

Like the Game Gear version: the game is the Game Boy Color's, and only what talks to the console is new.

- **Physics**: the GBC's `src/player.c` as it is; its three assembler functions are C here (`ws/tools/shared.py`). What objects,
  camera and animations do is cut out of the GBC's sources too.
- **Level, colours, objects**: converted from the GBC's own data when building. Nothing is converted while playing.
- **Music**: Geometry Dash Advance's 8-channel songs (`ws/music`), real samples mixed by the processor at 12 kHz, up to 43% of a frame. Tempo and
  start are set to the level's (`ws/tools/tempo.py`). Headphones get the Color's 16-bit output, the speaker channel 2.
- **Shades**: everything in a level has more shades than on the GBC, after Geometry Dash Advance (`ws/tools/shades.py`; its art in
  `ws/art`, MIT licence there). Blocks, spikes, thorns and bushes are its pieces where it has the same one (`gda_pairs.py` finds them by
  their place in its levels), the rest is shaded by rule. The background is its squares, 256 x 256, moving up and down slowly too; the ground is
  its fading squares; both are in the title, credits and help screens too. Shapes, places and hitboxes are the GBC's. The console's 16 palettes make room: map 1, ground 1, objects 3.
- **Menus**: the GBC's menu sources, compiled as they are but for a few places `ws/tools/menusrc.py` changes; `ws/src/gbc.c` shows what they
  write into the Game Boy's video memory. Left out: DMG LOOK and MUSIC FIX (settings of the Game Boy), the voice in the menu song (GDA's has none).
- **Saves**: the GBC's save manager in the cartridge's 8 KB of battery RAM.
- **Sound effects**: play, quit and level complete are the GBC's samples, a ninth voice of the mixer; the crash is the console's noise channel.
- **Picture**: 224 pixels of the level's width instead of 160. The player stands at 64 (`PLAYER_X` in `ws_level.h` and `convert.py`). The background moves in a layer of its own, so it also runs behind
  decorations. 59.7 frames a second, as on the Game Boy (201 lines a frame).

## Building

`python ws/tools/build.py [level ...]` with the Wonderful toolchain (gcc-ia16, target wswan) in `C:/msys64/opt/wonderful` or `$WONDERFUL`. Everything generated is in `ws/gen` and `ws/build`.

| | |
|---|---|
| `ws/src/play.c` | a level's frame: logic, map, tiles, objects, player |
| `ws/src/music.c`, `mix.S` | the music: mixer and output |
| `ws/src/mirror.c` | the mirror portals' curtain (the console's windows) |
| `ws/src/start.c`, `hud.c`, `end.c` | level start and crash; percent, ATTEMPT, trail, death effect; the end wall |
| `ws/src/over.c`, `finish.c` | pause and practice; NEW BEST, LEVEL COMPLETE, saving a run |
| `ws/src/menus.c`, `gbc.c`, `ws/menu` | which screen comes next; the GBC's screen for the menus |
| `ws/tools/shades.py` | the shades after Geometry Dash Advance |
| `ws/tools/gda_pairs.py` | which of its pieces belongs to which of ours (needs its repository next to this one; only after the levels' art changed) |
| `ws/tools/looks.py` | icons, buttons, the art over a level, sound effects |
| `ws/tools/convert.py` | levels: tiles, map, sprites, colours, logic |
| `ws/tools/music.py`, `xm.py` | songs: the modules played tick by tick, samples, loudness |
| `ws/tools/compare.py` | the same run on the GBC and here in Mesen: position, speed and hits, every frame |
| `ws/tools/menus.py` | pictures of the menus, here and on the GBC, with the same keys |
| `ws/tools/speed.py` | dropped frames |
| `ws/tools/check_xm.py`, `check_mixer.py` | the songs against libopenmpt; the sound through whole levels against the song, and its distance from what plays |
| `ws/tools/check_output.py` | what comes out of the headphones |
| `ws/tools/check_edge.py` | no tile gets another picture while it is still shown at the left edge |
| `ws/tools/check_map.py`, `check_colours.py` | every map cell on the screen against the level; the sky's colour against the GBC |

The menu sources are compiled with `-fno-ivopts`: without it GCC reads their ROM tables from RAM. The art over a level borrows tiles the map
does not show and puts them back.

Good to know: the console's fast copy (GDMA) only takes even addresses, both ends. The sprite table is read about line 142:
later than that is a dropped frame. The sound's own copying loses a
sample now and then to the fast copies, so the mixer asks where it is. ROM reads must not move across a bank switch (`BANK0`, `BANK1`
stop the compiler), and what only the interrupt reads must be volatile. Mesen plays negative headphone samples as noise: ours are unsigned.
