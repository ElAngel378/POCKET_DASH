# PC Engine level engine: the first scrolling test (PDLEVEL.pce)

The game itself has a newer engine: see GAME.md.

    python pce/tools/build_level.py [level]     # pce/bin/PDLEVEL.pce, Stereo Madness if none is given
    python pce/tools/check_level.py             # whole level in Mesen, every pixel against the level (--wave: moving up and down)
    python pce/tools/level_compile.py cycles    # sizes and limits of another level

UP / DOWN move the picture, I pauses, II hides the meters, RUN starts again. Meters: CPU now (16 frames'
average), the most so far, dropped frames.

## How the background shows through

A tile has four bit planes. Planes 0 and 1 hold the piece of moving background behind it, planes 2 and 3 the
object (nothing or 3 roles), so a colour is `role * 4 + background`. Each frame only planes 0 and 1 of the
tiles in use are rewritten (16 bytes each). "Dark" (the inside of blocks) has a darker colour for each background
colour, so it is see-through.

An object tile at one place of the 8 x 6 tile background pattern is a **slot** (256 at most).
`level_compile.py` plays the level and decides which slot holds what; `level_art.py` gets the looks from the
Game Boy version's own objects (`tools/compose.py`), without its one-palette-a-cell limits.

## Timing

- The rewrite (`pass`) starts when the beam reaches the ground, which never changes, or at the end of the
  picture when the ground is not on the screen. It must stay ahead of the beam; slots are ordered top to bottom.
- Rows on top can still be late (a frame-old background in a few tiles) with a crowded ceiling and the
  picture moved up. check_level.py --wave shows where.
- Only one of `main` and the interrupt may use the VDC at a time: `ready` decides.
- `$1402`: bit 1 is the picture, **bit 2 the timer (the music)**.

## Not there yet

Player, collisions, sprites (portals, coins, hanging balls), spinning saws, levels over 256 slots or
64 tile rows, compressed maps (about 75 KB for Stereo Madness).
