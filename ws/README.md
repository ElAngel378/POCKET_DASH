# Pocket Dash for the WonderSwan Color

`ws/bin/POCKETDASH.wsc`. So far one level, Stereo Madness, straight from switching on; the other levels and the menus come next.
A, B or up: jump. Start: pause.

Like the Game Gear version: the game is the Game Boy Color's, and only what talks to the console is new.

- **Physics**: the GBC's `src/player.c` as it is; its three assembler functions are C here (`ws/tools/shared.py`). What objects,
  camera and animations do is cut out of the GBC's sources too.
- **Level, colours, objects, music**: converted from the GBC's own data when building. Nothing is converted while playing.
- **Picture**: 224 pixels of the level's width instead of 160. The background moves in a layer of its own, so it also runs behind
  decorations. 59.7 frames a second, as on the Game Boy (201 lines a frame).

## Building

`python ws/tools/build.py [level ...]` with the Wonderful toolchain (gcc-ia16, target wswan) in `C:/msys64/opt/wonderful` or `$WONDERFUL`,
and Furnace (fur2gb) for the songs. Everything generated is in `ws/gen` and `ws/build`.

| | |
|---|---|
| `ws/src/play.c` | a level's frame: logic, map, tiles, objects, player; the music's interrupt |
| `ws/src/start.c`, `hud.c`, `end.c` | level start and crash; percent, ATTEMPT, trail, death effect; the end wall |
| `ws/tools/convert.py` | levels: tiles, map, sprites, colours, logic |
| `ws/tools/songs.py` | songs: what they do to the Game Boy's sound chip, for the WonderSwan's |
| `ws/tools/compare.py` | the same run on the GBC and here in Mesen: position, speed and hits, every frame |
| `ws/tools/speed.py` | dropped frames; `check_music.py`: loudness and pitch against Furnace |

Good to know: the console's fast copy (GDMA) only takes even addresses, both ends. The sprite table is read about line 142:
later than that is a dropped frame.
