# Pocket Dash for the WonderSwan Color

`ws/bin/POCKETDASH.wsc`. All 21 levels, straight from switching on; the menus come next.
A, B or up: jump. Start: pause. Left or right in the pause: another level (until the menus are there).

Like the Game Gear version: the game is the Game Boy Color's, and only what talks to the console is new.

- **Physics**: the GBC's `src/player.c` as it is; its three assembler functions are C here (`ws/tools/shared.py`). What objects,
  camera and animations do is cut out of the GBC's sources too.
- **Level, colours, objects**: converted from the GBC's own data when building. Nothing is converted while playing.
- **Music**: Geometry Dash Advance's 8-channel songs (`ws/music`), real samples mixed by the processor at 12 kHz, up to 43% of a frame. Tempo and
  start are set to the level's (`ws/tools/tempo.py`). Headphones get the Color's 16-bit output, the speaker channel 2.
- **Picture**: 224 pixels of the level's width instead of 160. The background moves in a layer of its own, so it also runs behind
  decorations. 59.7 frames a second, as on the Game Boy (201 lines a frame).

## Building

`python ws/tools/build.py [level ...]` with the Wonderful toolchain (gcc-ia16, target wswan) in `C:/msys64/opt/wonderful` or `$WONDERFUL`. Everything generated is in `ws/gen` and `ws/build`.

| | |
|---|---|
| `ws/src/play.c` | a level's frame: logic, map, tiles, objects, player |
| `ws/src/music.c`, `mix.S` | the music: mixer and output |
| `ws/src/mirror.c` | the mirror portals' curtain (the console's windows) |
| `ws/src/start.c`, `hud.c`, `end.c` | level start and crash; percent, ATTEMPT, trail, death effect; the end wall |
| `ws/tools/convert.py` | levels: tiles, map, sprites, colours, logic |
| `ws/tools/music.py`, `xm.py` | songs: the modules played tick by tick, samples, loudness |
| `ws/tools/compare.py` | the same run on the GBC and here in Mesen: position, speed and hits, every frame |
| `ws/tools/speed.py` | dropped frames |
| `ws/tools/check_xm.py`, `check_mixer.py` | the songs against libopenmpt; the sound through whole levels against the song, and its distance from what plays |
| `ws/tools/check_output.py` | what comes out of the headphones |
| `ws/tools/check_map.py`, `check_colours.py` | every map cell on the screen against the level; the sky's colour against the GBC |

Good to know: the console's fast copy (GDMA) only takes even addresses, both ends. The sprite table is read about line 142:
later than that is a dropped frame. The sound's own copying loses a
sample now and then to the fast copies, so the mixer asks where it is. ROM reads must not move across a bank switch (`BANK0`, `BANK1`
stop the compiler), and what only the interrupt reads must be volatile. Mesen plays negative headphone samples as noise: ours are unsigned.
