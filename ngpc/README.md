# Pocket Dash, Neo Geo Pocket Color

The WonderSwan Color version's code (`ws/`) on SNK's handheld, with the Game Boy Color's physics. All 21 levels play, with music.
Not there yet: menus, saves, practice mode, NEW BEST, LEVEL COMPLETE, sampled sounds (only the crash has a sound).

Jump: A. Option: pause; there, left / right go to another level, Option goes on.

## Build and play
    python ngpc/tools/build.py          # ngpc/bin/POCKETDASH.ngc (4 MB); about a minute when levels change
    python ngpc/tools/play.py [level]   # a window: arrows, Z / space A, X B, Enter Option, Esc quits

Needs the WonderSwan's `ia16-elf-gcc`, and NgpCraft's toolchain (its assembler's encoder) and emulator (its core), in
`C:/msys64/opt/ngpc` or `$NGPC` (`tools/kit.py`). `play.py` also needs pygame and numpy.

## How it works
- **C**: gcc for the 8086 compiles, `translate.py` turns its assembly into TLCS-900/H (registers, flags and calls are nearly the same),
  `link.py` places it. A far pointer is segment = address >> 16, offset = address & 0xFFFF. Register bank 0 runs the game, bank 1 holds
  es / ds, bank 3 is the BIOS's. Near constants live in RAM, only `.farrodata` in the ROM. `"@@ instr"` in an asm statement is native.
- **By hand** (`lib.py`): objects, sprites, map columns, the mirror portal's sprites and colours; the speed is there.
- **Picture**: 160 x 152; plane 1 the level, plane 2 the background, 64 sprites, 512 tiles. A map palette has 3 colours, 16 palettes a plane:
  `convert.py` joins the nearest colours of tiles with more.
- **Music**: `music/NeoGeoPocket/*.fur`, Furnace songs for this chip, to be edited by hand (`fur_ngpc.py` made them from the Game Boy's and never
  overwrites an edited one): squares down to G-2, the noise with the Game Boy's pitches. Dry Out and Base After Base are the Game Gear's.
  `music_ngpc.py` turns them into streams (needs Furnace: `$FURNACE`), the sound processor plays them (`sound.c`).
  The bass's real octave plays on the noise channel whenever no drum sounds (`DEEP_BASS=0` when building: without).

## Tests (emulator core with timing measured on a real console)
| | |
|---|---|
| `compare.py` | every frame against runs of the GBC game (`build/gbc_*.txt`): position, speed, gravity, mode, picture, deaths |
| `limits.py` | late frames, and where 64 sprites do not do |
| `check_pause.py`, `check_sound.py` | pause and changing levels; the chip against the song's data |
| `check_songs.py` | every note of the songs against the Game Gear's |
| `shots.py`, `prof.py` | pictures of a level; where the time of late frames goes |

Known: a few full places want more than 64 sprites, parts of objects are missing there (`limits.py` lists them); during the mirror portal's
curtain the percentage is cut off too.
